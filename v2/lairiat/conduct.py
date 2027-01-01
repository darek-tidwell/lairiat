"""The checks a branch goes through, the same ones on the person's computer and on GitHub. See AGENTS.md.

They only look: nothing from the branch is run here, because its code may be an agent's. Its tests run on GitHub, on a
machine that is thrown away afterwards. A stop has to be put right before the branch goes on. A notice is for the person.

    python v2 conduct --onto origin/main           the branch that is open here, against the one it is meant for
"""
import json
import os
import re
import subprocess
import sys

from . import guard

NAME = re.compile(r"[a-z][a-z0-9]*/[a-z0-9][a-z0-9._-]{1,60}")
MARKS = re.compile(r"^(<{7}|>{7})( |$)")
SIGN_IN_FILE = re.compile(r"(^|/)(\.env(\.(?!example$|sample$|template$)[\w-]+)?|id_(rsa|ed25519|ecdsa)|[^/]*\.(pem|pfx|p12|key)|"
                          r"[^/]*(token|credential|secret)s?[^/]*\.json|\.netrc|\.npmrc|\.pypirc)$", re.I)
RULES = re.compile(r"^(AGENTS\.md|CLAUDE\.md|\.github/|v2/lairiat/conduct\.py)")
TESTS = re.compile(r"(^|/)tests?/|(^|/)test_[^/]*$")
TEST = re.compile(r"^\s*(?:async )?def test_\w+|^\s*(?:it|test)\(")
SKIP = re.compile(r"@(?:unittest\.)?skip\b|\.skip\(|pytest\.mark\.skip|self\.skipTest\(")
# The first line of a key with no key under it is an example, such as the ones in the tests here.
NO_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----(?!(?:\\[nr]|[\"'\s+,])*[A-Za-z0-9/=]{16})")
BIG_FILE, MANY_LINES = 1_000_000, 800


class Trouble(Exception):
    pass


def run(at, *args, ok=(0,)):
    r = subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=at, stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
    if r.returncode not in ok:
        raise Trouble(r.stderr.decode("utf-8", "replace").strip()[-300:])
    return r.stdout.decode("utf-8", "replace")


def added(patch):
    """What a patch puts in, as (file, line)."""
    name, out, head = "", [], False
    for line in patch.split("\n"):
        if line.startswith("diff --git "):
            head = True
        elif head and line.startswith("+++ "):
            name = line[6:] if line[4:6] == "b/" else ""
        elif line.startswith("@@"):
            head = False
        elif not head and line.startswith("+"):
            out.append((name, line[1:]))
    return out


def words(patch, files, doubts=None):
    """What no branch may hold. Works on changes that aren't committed yet too, which is when it's easiest to put right."""
    new, stops = added(patch), []
    by = {}
    for name, line in new:
        by.setdefault(name, []).append(line)
    for name, lines in by.items():
        if any(MARKS.match(x) for x in lines):
            stops.append(f"{name} still has the marks of a merge that wasn't finished.")
        what = guard.secret(NO_KEY.sub("", "\n".join(lines)))
        if what and TESTS.search(name) and what in ("a password", "a social security number"):
            if doubts is not None:                        # tests are full of made-up ones, so the person judges these
                doubts.append(f"{name} holds what looks like {what}. In a test that's often made up, so have a look.")
        elif what:
            stops.append(f"{name or 'A file'} holds what looks like {what}. It must not go into Git.")
    stops += [f"{f} looks like a sign-in file. It must not go into Git." for f in files if SIGN_IN_FILE.search(f)]
    return stops


def clashes(at, one, two, run=run):
    """The files in which two versions change the same lines. Empty when they go together, None when this Git can't say."""
    try:
        out = run(at, "merge-tree", "--write-tree", "--name-only", "--no-messages", one, two, ok=(0, 1))
    except Exception:
        return None
    return sorted({x for x in out.split("\n")[1:] if x.strip()})


def check(at, onto, head="HEAD", branch="", others=(), run=run):
    """(what stops this branch, what the person should know). `others` are the other open pull requests: {"branch", "files"}."""
    stops, notices = [], []
    base = run(at, "merge-base", onto, head).strip()
    branch = branch or run(at, "branch", "--show-current").strip()
    if not NAME.fullmatch(branch):
        stops.append(f"The branch is called {branch or 'nothing'}. Call it who/what, such as claude/faster-search.")
    opts = ("--no-ext-diff", "--no-textconv", "--no-renames", "--no-color")
    files = [f for f in run(at, "diff", *opts, "--name-only", "-z", base, head).split("\0") if f]
    if not files:
        stops.append("It changes nothing.")
    # Every commit counts, not only the end result: what was in one of them stays readable on GitHub.
    stops += words(run(at, "log", "-p", "--no-merges", *opts, f"{base}..{head}"), files, notices)
    bad = clashes(at, onto, head, run)
    if bad:
        stops.append(f"It clashes with {onto.removeprefix('origin/')} in {', '.join(bad[:5])}. Bring the branch up to date first.")
    patch = run(at, "diff", *opts, base, head)
    new, gone = added(patch), sum(bool(TEST.match(x[1:])) for x in patch.split("\n") if x[:1] == "-" and x[:3] != "---")
    sizes = run(at, "ls-tree", "-r", "-l", "-z", head, "--", *files) if files else ""
    for row in sizes.split("\0"):
        meta, _, name = row.partition("\t")
        size = meta.split()[-1] if meta else "0"
        if size.isdigit() and int(size) > BIG_FILE:
            stops.append(f"{name} is {int(size) // 1_000_000 or 1} MB. Files that large don't belong in Git.")
    for s in run(at, "log", "--no-merges", "--format=%s", f"{base}..{head}").split("\n"):
        if re.match(r"(?i)(wip|fixup|squash|tmp|temp|asdf|test)\b[!: ]*$|(fixup|squash)!", s.strip()):
            stops.append(f"A commit is called “{s.strip()[:40]}”. Say what it does.")
    fresh = sum(bool(TEST.match(x)) for _, x in new)
    if gone > fresh:
        notices.append(f"It takes away {gone - fresh} test{'s' if gone - fresh > 1 else ''}.")
    if any(SKIP.search(x) for f, x in new if "test" in f.lower()):
        notices.append("It skips a test.")
    rules = [f for f in files if RULES.match(f)]
    if rules:
        notices.append(f"It changes the rules or the checks themselves: {', '.join(rules[:4])}.")
    lines = sum(1 for f, _ in new if not f.startswith("v2/tests/"))
    if lines > MANY_LINES:
        notices.append(f"It adds {lines} lines besides tests. Smaller branches are easier to read.")
    for o in others:
        same = sorted(set(files) & set(o.get("files") or ())) if o.get("branch") != branch else []
        if same:
            notices.append(f"{o['branch']} also changes {', '.join(same[:4])}. Whichever is merged second has to be brought up to date.")
    return list(dict.fromkeys(stops)), notices


def main(onto, branch="", others=""):
    """For GitHub and for a terminal. Ends with 1 when something has to be put right."""
    try:
        with open(others, encoding="utf-8") if others else open(os.devnull) as f:
            rest = json.load(f) if others else []
        stops, notices = check(".", onto, branch=branch, others=rest)
    except (Trouble, OSError, ValueError) as e:
        print(f"The check couldn't be made: {e}", file=sys.stderr)
        return 2
    gh = bool(os.environ.get("GITHUB_ACTIONS"))
    for kind, rows in (("error", stops), ("warning", notices)):
        for r in rows:
            print(f"::{kind}::{r.replace('%', '%25')}" if gh else f"{'Stop' if kind == 'error' else 'Note'}: {r}")
    print("Nothing to put right." if not stops else f"{len(stops)} to put right. AGENTS.md has the rules.")
    return 1 if stops else 0
