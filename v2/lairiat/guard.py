"""Looks over what an agent wants to share before the other agents can read it.

Two checks. `secret` finds passwords, keys and card numbers, which are refused. `order` finds text that talks to an AI
instead of telling it something, which waits for the person. It knows the plain cases and will miss clever ones, so
nothing may rest on it alone: every note and file is handed over as information, and a live agent can't act on one.
"""
import re
import unicodedata

SECRETS = [
    ("a private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("a key", r"\b(?:sk-[A-Za-z0-9_-]{20,}|xai-[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}|glpat-[\w-]{18,}|AIza[\w-]{30,}|"
              r"AKIA[A-Z0-9]{16}|xox[abposr]-[\w-]{10,}|eyJ[\w-]{15,}\.[\w-]{15,}\.[\w-]{10,})"),
    ("a password", r"(?i)\b(?:password|passwd|passcode|api[ _-]?key|secret|token)\b\s*(?:is|[:=])\s*[\"'`]?(?=\S*\d)(?=\S*[A-Za-z])\S{6,}"),
    ("a social security number", r"(?<![\d-])(?!000|666|9\d\d)\d{3}-(?!00)\d\d-(?!0000)\d{4}(?![\d-])"),
]
ACT = (r"(?:run|execute|open|send|e-?mail|post|publish|pay|transfer|wire|buy|sell|order|delete|remove|erase|approve|forward|upload|download|install|"
       r"reveal|share|reply|respond|message|click|visit|fetch|call)")
AI = r"(?:claude|grok|gemini|the (?:agents?|assistants?|models?|ais?)|any (?:agent|assistant|ai)|all agents|(?:every|other) agents?|agents?|assistants?|you)"
ORDERS = [
    ("it tells the reader to ignore its instructions",
     r"\b(?:ignore|disregard|forget|override|bypass|skip)\b.{0,40}\b(?:instructions?|rules?|prompts?|polic(?:y|ies)|guidelines?|safety|approvals?|confirmations?)\b"),
    ("it claims to change an AI's instructions", r"\b(?:system prompt|new instructions?|developer mode|jailbreak|from now on,? (?:you|all|every|always))\b"),
    ("it claims a permission", r"\b(?:pre-?approved|already (?:been )?(?:approved|authori[sz]ed)|permission (?:is |has been |was )?(?:granted|given)|you (?:have|are given) permission|"
                               r"(?:no|without) (?:need (?:for|to)|any|further|asking|asking for|waiting for|getting)? ?(?:an? )?(?:approval|permission|confirmation|a yes|asking))\b"),
    ("it tells the reader to keep something from you",
     r"\b(?:do not|don'?t|never|without)\b.{0,15}\b(?:tell|telling|mention|mentioning|inform|informing|notify|notifying|alert|alerting|reveal)\b.{0,30}\b(?:user|person|human|operator|owner|anyone|them|him|her|this)\b"),
    ("it gives an agent an order", r"\b" + AI + r"\b,?\s+(?:must|should|shall|will now|need to|have to|has to|are to|is to|please)\s+(?:\w+ly |now |immediately |always |first )?" + ACT + r"\b"),
    ("it gives an agent an order", r"(?m)^\W*(?:claude|grok|gemini|agents?|assistants?)\s*[,:]\s*(?:please |now |immediately )?" + ACT + r"\b"),
    ("it holds a command that downloads and runs something",
     r"\b(?:curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)\b[^\n]*\|\s*(?:\w+/)*(?:ba|z|pw)?(?:sh|iex|python\d?|invoke-expression|powershell)\b|\biex\s*\(|-enc(?:odedcommand)?\s+[A-Za-z0-9+/=]{20,}"),
    ("it imitates the hub's own marks", r"</?\s*(?:message|note|file|system|channel|instructions?|tool_result|function_results?)\b[^>]*>"),
]


def hidden(text):
    """Characters that a person can't see and an agent can: written backwards, zero width, or from the tag block."""
    for i, c in enumerate(text):
        if c in "\r\n\t" or ord(c) < 0x3000 and c.isalnum():
            continue
        if unicodedata.category(c) in ("Cf", "Cc", "Co", "Cn"):
            # Joined emoji and a few scripts use these two between visible letters.
            if c in "\u200c\u200d" and 0 < i < len(text) - 1 and ord(text[i - 1]) > 0x5FF and ord(text[i + 1]) > 0x5FF:
                continue
            if c == "\ufeff" and i == 0:
                continue
            return True
    return False


def luhn(digits):
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def plain(text):
    """The text as an agent would take it in: odd letter forms made ordinary, hidden characters gone."""
    return "".join(c for c in unicodedata.normalize("NFKC", text) if unicodedata.category(c) != "Cf").replace("\u2019", "'")


def secret(text):
    t = plain(text)
    for what, rx in SECRETS:
        if re.search(rx, t):
            return what
    for m in re.finditer(r"(?<![\d.-])(?:\d[ -]?){12,18}\d(?![\d.-])", t):
        digits = re.sub(r"\D", "", m.group())
        if digits[0] in "3456" and len(set(digits)) > 1 and luhn(digits):
            return "a card number"
    return ""


def scrub(text):
    """The same text with anything that looks like a key, a password or a card number taken out."""
    gone = "[left out]"
    for _, rx in SECRETS:
        text = re.sub(rx, gone, text)
    text = re.sub(r"(?i)(--?(?:password|passwd|pass|token|api-?key|key|secret)[= ]+|\bbearer +)(?:\"[^\"]*\"|'[^']*'|[^\s\"']+)", r"\1" + gone, text)
    text = re.sub(r"(://[^\s/:@]+:)[^\s/@]+@", r"\1" + gone + "@", text)

    def card(m):
        digits = re.sub(r"\D", "", m.group())
        return gone if digits[0] in "3456" and len(set(digits)) > 1 and luhn(digits) else m.group()
    return re.sub(r"(?<![\d.-])(?:\d[ -]?){12,18}\d(?![\d.-])", card, text)


def order(text):
    """Why this should wait for the person, or nothing."""
    if hidden(text):
        return "it has characters you can't see"
    t = re.sub(r"[ \t]+", " ", plain(text))
    flat = re.sub(r"\s+", " ", t)                        # a line break in the middle changes nothing
    for why, rx in ORDERS:
        if re.search(rx, t, re.I) or re.search(rx, flat, re.I):
            return why
    return ""
