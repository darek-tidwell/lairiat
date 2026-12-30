'use strict';
{
const $ = id => document.getElementById(id);
const S = {agents: new Map(), msgs: new Map(), asks: new Map(), pages: [], projects: [], me: 'you', label: 'You', view: 'talk',
  to: new Set(), re: null, only: '', who: '', q: '', found: null, newer: 0, page: null, bridge: ''};
const OPEN = ['waiting', 'seen', 'working', 'stuck'];

/* ---- small helpers ---- */
// Every value from the hub is placed as text, never as markup: messages are written by other programs.
function h(tag, props, ...kids) {
  const [name, ...cls] = tag.split('.');
  const e = document.createElement(name || 'div');
  if (cls.length) e.className = cls.join(' ');
  for (const [k, v] of Object.entries(props || {})) {
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v === true && !k.startsWith('aria-')) e.setAttribute(k, '');
    else if (v != null && (v !== false || k.startsWith('aria-'))) e.setAttribute(k, v);
  }
  e.append(...kids.flat().filter(k => k != null && k !== false));
  return e;
}
const NS = 'http://www.w3.org/2000/svg';
function loop(name, cls = '') {
  const s = document.createElementNS(NS, 'svg'), c = document.createElementNS(NS, 'circle'), t = document.createElementNS(NS, 'text');
  s.setAttribute('viewBox', '0 0 30 30'); s.setAttribute('class', `loop ${color(name)} ${cls}`); s.setAttribute('aria-hidden', 'true');
  c.setAttribute('cx', 15); c.setAttribute('cy', 15); c.setAttribute('r', 13);
  t.setAttribute('x', 15); t.setAttribute('y', 19.6); t.textContent = label(name)[0].toUpperCase();
  s.append(c, t); return s;
}
const label = n => n === 'you' ? S.label : n === 'hub' ? 'Lairiat' : S.agents.get(n)?.label || n;
const color = n => n === 'you' || n === 'hub' ? n : ['claude', 'gemini', 'grok'].includes(S.agents.get(n)?.color) ? S.agents.get(n).color : 'other';
const names = l => l.map(label).join(', ');
function span(ms) {
  const s = Math.max(0, Math.round(ms / 1000));
  return s < 60 ? `${s}s` : s < 3600 ? `${Math.floor(s / 60)}m` : s < 86400 ? `${Math.floor(s / 3600)}h ${Math.floor(s % 3600 / 60)}m` : `${Math.floor(s / 86400)}d`;
}
const clock = t => new Date(t).toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'});
const dayKey = t => new Date(t).toDateString();
function dayName(t) {
  const d = new Date(t), y = new Date(); y.setDate(y.getDate() - 1);
  return dayKey(t) === new Date().toDateString() ? 'Today' : dayKey(t) === y.toDateString() ? 'Yesterday'
    : d.toLocaleDateString([], {weekday: 'long', month: 'long', day: 'numeric'});
}
const short = (s, n = 90) => { s = s.replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n - 1) + '…' : s; };
async function api(method, path, body) {
  let r;
  try {
    r = await fetch(path, {method, headers: method === 'GET' ? {} : {'Content-Type': 'application/json', 'X-Lairiat': '1'}, body: body && JSON.stringify(body)});
  } catch { throw new Error('The hub isn’t answering. Check that its window is still open.'); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(d.error || `The hub said ${r.status}.`), {data: d, status: r.status});
  return d;
}
const oops = e => { $('oops').textContent = e ? e.message : ''; };
const tick = (since, pre = '') => h('time', {'data-since': since}, pre + span(Date.now() - since));

/* ---- message text: a small, safe subset of Markdown ---- */
function inline(text) {
  const out = [], rx = /`([^`\n]+)`|\*\*([^*\n]+)\*\*|(https?:\/\/[^\s<>"')\]]+[^\s<>"')\].,;:!?])/g;
  let at = 0, m;
  while ((m = rx.exec(text))) {
    out.push(text.slice(at, m.index));
    out.push(m[1] ? h('code', {}, m[1]) : m[2] ? h('strong', {}, m[2]) : h('a', {href: m[3], target: '_blank', rel: 'noopener noreferrer'}, m[3]));
    at = rx.lastIndex;
  }
  out.push(text.slice(at)); return out;
}
function rich(text) {
  const box = h('div.text'), lines = text.split('\n');
  let para = [], list = null;
  const flush = () => { if (para.length) box.append(h('p', {}, para.flatMap((l, i) => i ? [h('br'), ...inline(l)] : inline(l)))); para = []; };
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i]; let m;
    if (/^```/.test(l)) {
      flush(); list = null; const code = [];
      while (++i < lines.length && !/^```/.test(lines[i])) code.push(lines[i]);
      box.append(h('pre', {}, h('code', {}, code.join('\n'))));
    } else if ((m = l.match(/^\s*(?:[-*•]|(\d+)[.)])\s+(.*)/))) {
      flush(); const kind = m[1] ? 'ol' : 'ul';
      if (!list || list.localName !== kind) box.append(list = h(kind, {start: m[1] && m[1] !== '1' ? m[1] : null}));
      list.append(h('li', {}, inline(m[2])));
    } else if ((m = l.match(/^#{1,6}\s+(.*)/))) { flush(); list = null; box.append(h('h3', {}, inline(m[1])));
    } else if (!l.trim()) { flush(); if (!/^\s*(?:[-*•]|\d+[.)])\s/.test(lines[i + 1] || '')) list = null;
    } else { list = null; para.push(l); }
  }
  flush(); return box;
}

/* ---- talk ---- */
const asksOf = seq => [...S.asks.values()].filter(a => a.seq === seq);
function track(a) {
  const n = label(a.agent), say = {
    waiting: [h('b', {}, `${n}: waiting `), tick(a.created)],
    seen: [h('b', {}, `${n}: handed over `), tick(a.seen || a.created)],
    working: [h('b', {}, `${n}: working `), tick(a.claimed || a.created)],
    done: [h('b', {}, `${n} answered `), `in ${span(a.closed - a.created)}`],
    stuck: [h('b', {}, `${n} is stuck. `), a.note || ''], dropped: [`${n}: dropped`]}[a.state];
  return h(`span.${a.state}`, {title: a.state === 'waiting' ? a.note : null}, say);
}
function msgNode(m) {
  const re = m.reply_to && S.msgs.get(m.reply_to), text = rich(m.body), asks = asksOf(m.seq);
  const n = h('article.msg', {id: `m${m.seq}`, 'data-day': dayKey(m.at)}, loop(m.sender), h('div', {},
    h('div.who', {}, h('strong', {}, label(m.sender)), m.targets.length ? h('span', {}, `to ${names(m.targets)}`) : null,
      m.project ? h('span', {}, m.project) : null, m.door === 'carried' ? h('span', {}, 'pasted in by hand') : null,
      m.door === 'import' ? h('span', {}, 'from the old log') : null,
      h('time.at', {datetime: new Date(m.at).toISOString(), title: `Message ${m.seq}, ${new Date(m.at).toLocaleString()}`}, clock(m.at))),
    m.reply_to ? h('button.re', {type: 'button', onclick: () => jump(m.reply_to)}, re ? `Re: ${short(re.body)}` : `Re: message ${m.reply_to}`) : null,
    text, asks.length ? h('div.track', {}, asks.map(track)) : null,
    h('div.act', {}, h('button.quiet', {type: 'button', onclick: () => reply(m)}, 'Reply'),
      h('button.quiet', {type: 'button', onclick: e => copy(m.body, e.target)}, 'Copy'))));
  if (m.body.length > 1400) {
    text.classList.add('fold');
    const b = h('button.quiet', {type: 'button', onclick: () => { text.classList.toggle('fold'); b.textContent = text.classList.contains('fold') ? 'Show all' : 'Show less'; }}, 'Show all');
    text.after(b);
  }
  return n;
}
const shown = m => (!S.only || m.project === S.only) && (!S.who || m.sender === S.who || m.targets.includes(S.who));
const list = () => (S.found || [...S.msgs.values()].sort((a, b) => a.seq - b.seq)).filter(shown);
const nearEnd = () => { const f = $('feed'); return f.scrollHeight - f.scrollTop - f.clientHeight < 120; };
const toEnd = () => { $('feed').scrollTop = $('feed').scrollHeight; S.newer = 0; $('fresh').hidden = true; };
function drawFeed(end = true) {
  const out = []; let day = '';
  for (const m of list()) {
    if (dayKey(m.at) !== day) { day = dayKey(m.at); out.push(h('div.day', {}, dayName(m.at))); }
    out.push(msgNode(m));
  }
  $('log').replaceChildren(...(out.length ? out : [h('p.none', {}, S.found || S.only || S.who ? 'Nothing matches.' : 'No messages yet. Pick an agent below and ask it something.')]));
  $('older').hidden = !!S.found || !S.msgs.size || Math.min(...S.msgs.keys()) <= 1;
  $('clear').hidden = !(S.q || S.only || S.who);
  if (end) toEnd();
}
function addMsg(m) {
  if (S.msgs.has(m.seq)) return;
  S.msgs.set(m.seq, m); addProject(m.project);
  if (S.found || !shown(m)) return;
  const stick = nearEnd() || m.sender === S.me, last = $('log').lastElementChild;
  if (last?.classList.contains('none')) $('log').replaceChildren();
  if (!last || last.dataset.day !== dayKey(m.at)) $('log').append(h('div.day', {}, dayName(m.at)));
  $('log').append(msgNode(m));
  if (stick && S.view === 'talk') toEnd();
  else { S.newer++; $('fresh').textContent = `${S.newer} new message${S.newer > 1 ? 's' : ''}`; $('fresh').hidden = false; }
}
function redrawMsg(seq) { const m = S.msgs.get(seq), n = $(`m${seq}`); if (m && n) n.replaceWith(msgNode(m)); }
async function jump(seq) {
  if (S.q || S.only || S.who) { S.q = S.only = S.who = $('find').value = $('only').value = ''; S.found = null; drawFeed(false); drawCrew(); }
  show('talk');
  if (!S.msgs.has(seq)) { await older(seq).catch(oops); }
  const n = $(`m${seq}`); if (!n) return;
  n.scrollIntoView({block: 'center'}); n.classList.remove('flash'); void n.offsetWidth; n.classList.add('flash');
}
async function older(until) {
  let first = Math.min(...S.msgs.keys());
  for (let i = 0; i < 20; i++) {
    const d = await api('GET', `/api/messages?limit=200&before=${first}`);
    d.messages.forEach(m => S.msgs.set(m.seq, m));
    if (!d.messages.length || !until || d.messages[0].seq <= until) break;
    first = d.messages[0].seq;
  }
  const f = $('feed'), from = f.scrollHeight - f.scrollTop; drawFeed(false); f.scrollTop = f.scrollHeight - from;
}
async function copy(text, b) {
  const was = b.textContent;
  try { await navigator.clipboard.writeText(text); b.textContent = 'Copied'; } catch { b.textContent = 'Couldn’t copy'; }
  setTimeout(() => { b.textContent = was; }, 1500);
}

/* ---- composer ---- */
function reply(m) {
  S.re = m.seq; S.to = new Set((m.sender === S.me ? m.targets : [m.sender]).filter(n => S.agents.has(n)));
  $('re').hidden = false; $('re').firstElementChild.textContent = `Replying to ${label(m.sender)}: ${short(m.body, 70)}`; drawTo(); $('text').focus();
}
function unreply() { S.re = null; $('re').hidden = true; }
function drawTo() {
  $('to').replaceChildren(...[...S.agents.values()].map(a => {
    const b = h('button', {type: 'button', 'aria-pressed': S.to.has(a.name), onclick: () => {
      const on = !S.to.has(a.name); on ? S.to.add(a.name) : S.to.delete(a.name); b.setAttribute('aria-pressed', on); remember();
    }}, a.label);
    return b;
  }));
}
function remember() { try { localStorage.setItem('lairiat-to', JSON.stringify([...S.to])); } catch {} }
function saveDraft() { try { localStorage.setItem('lairiat-draft', $('text').value); } catch {} }
async function send(e) {
  e?.preventDefault(); oops();
  const body = $('text').value.trim(); if (!body) return $('text').focus();
  if ($('need').checked && !S.to.size) return oops(new Error('Pick who should answer, or turn off “Needs an answer”.'));
  $('go').disabled = true;
  S.sending = S.sending?.body === body ? S.sending : {body, id: crypto.randomUUID()};      // a retry is the same message, not a second one
  try {
    addMsg(await api('POST', '/api/messages', {to: [...S.to], body, kind: $('need').checked ? 'ask' : 'message', project: $('project').value.trim(),
      reply_to: S.re, client_id: S.sending.id}));
    $('text').value = ''; S.sending = null; saveDraft(); unreply(); toEnd();
  } catch (err) { oops(err); }
  $('go').disabled = false; $('text').focus();
}
function addProject(p) {
  if (!p || S.projects.includes(p)) return;
  S.projects.push(p); drawProjects();
}
function drawProjects() {
  $('projects').replaceChildren(...S.projects.map(p => h('option', {value: p})));
  $('only').replaceChildren(h('option', {value: ''}, 'All projects'), ...S.projects.map(p => h('option', {value: p}, p))); $('only').value = S.only;
}

/* ---- agents ---- */
const live = a => a.live || Date.now() - (a.last || 0) < 45000;
const busy = a => a.running || [...S.asks.values()].some(x => x.agent === a.name && x.state === 'working');
const mood = a => busy(a) ? 'busy' : live(a) ? 'live' : '';
function condition(a) {
  return busy(a) ? 'Working' : a.live ? 'Listening' : live(a) ? 'Connected' : a.wake ? (S.paused ? 'Asleep, wake-ups paused' : 'Asleep, wakes when asked') : 'Asleep';
}
function drawCrew() {
  $('crew').replaceChildren(...[...S.agents.values()].map(a => h('li', {}, h('button', {type: 'button', 'aria-pressed': S.who === a.name,
    title: `Show only messages with ${a.label}`, onclick: () => { S.who = S.who === a.name ? '' : a.name; show('talk'); drawCrew(); drawFeed(); }},
    loop(a.name, mood(a)), h('span', {}, a.label, h('small', {}, condition(a)))))));
}
async function drawAgents() {
  let all = [...S.asks.values()];
  try { all = (await api('GET', '/api/requests?all=1')).requests; } catch {}
  if (S.view !== 'agents') return;
  const cards = [...S.agents.values()].map(a => {
    const took = all.filter(x => x.agent === a.name && x.state === 'done').map(x => x.closed - x.created).sort((x, y) => x - y);
    const waiting = all.filter(x => x.agent === a.name && OPEN.includes(x.state));
    const paste = h('textarea', {rows: 4, 'aria-label': `Answer from ${a.label}`, placeholder: `Paste ${a.label}’s answer`});
    const say = h('p.bad', {role: 'alert'});
    const carry = h('div.carry', {hidden: true}, paste, h('div.row', {}, h('button.go', {type: 'button', onclick: async () => {
      try { await api('POST', '/api/messages', {as: a.name, to: [], body: paste.value, reply_to: waiting[0].seq, kind: 'result'}); drawAgents(); } catch (e) { say.textContent = e.message; }
    }}, waiting[0] ? `Post as the answer to “${short(waiting[0].body, 40)}”` : 'Post')), say);
    return h('div.crewcard', {}, loop(a.name, mood(a)), h('div', {}, h('h3', {}, a.label), h('p', {}, condition(a)),
      h('p', {}, took.length ? ['Usually answers in ', h('b', {}, span(took[Math.floor(took.length / 2)])), `, from ${took.length} request${took.length > 1 ? 's' : ''}`] : 'No answers yet'),
      h('p', {class: a.program && !a.found ? 'bad' : null}, a.program ? (a.found ? `Lairiat can start “${a.program}” on this computer.` : `“${a.program}” isn’t installed on this account, so Lairiat can’t wake it.`) : 'No program set, so it can’t be woken.'),
      live(a) || a.last ? null : h('p', {}, 'It hasn’t connected since Lairiat started. To set it up, open “Connect agents” in the Lairiat folder.'),
      a.last_run ? h('p', {class: a.last_run.ok ? null : 'bad'}, a.last_run.ok ? `Last wake-up ${clock(a.last_run.at)}, ${a.last_run.seconds}s` : `Last wake-up failed: ${a.last_run.note}`) : null),
      h('label.switch', {}, wakeBox(a, say), h('i'), 'Wake when asked'),
      waiting.length ? h('div.row', {}, h('button', {type: 'button', onclick: async e => { const b = e.target; try { copy((await api('GET', `/api/brief?agent=${a.name}`)).brief, b); } catch (x) { say.textContent = x.message; } }}, 'Copy its requests'),
        h('button', {type: 'button', onclick: () => { carry.hidden = !carry.hidden; if (!carry.hidden) paste.focus(); }}, 'Paste an answer')) : null, carry);
  });
  const ask = 'Notification' in window && Notification.permission === 'default' && h('div.row', {}, h('button', {type: 'button', onclick: async () => { await Notification.requestPermission(); drawAgents(); }}, 'Alert me on this computer when something needs me'));
  $('agents').replaceChildren(h('h2', {}, 'Agents'), h('p.none', {}, 'Waking starts the agent’s own program once for each request, and uses that plan’s limits. It’s off until you turn it on.'), h('div', {}, cards), ask || '',
    h('p.none', {}, 'An agent that only works with files can use ', h('code', {}, S.bridge), '.'));
}
function wakeBox(a, say) {
  const box = h('input', {type: 'checkbox', disabled: !a.program});
  box.checked = a.wake;
  box.addEventListener('change', async () => { try { await api('POST', '/api/settings', {wake: {[a.name]: box.checked}}); } catch (e) { box.checked = !box.checked; say.parentElement.hidden = false; say.textContent = e.message; } });
  return box;
}

/* ---- for you, and requests ---- */
const mine = () => [...S.asks.values()].filter(a => a.agent === S.me && OPEN.includes(a.state)).sort((a, b) => a.seq - b.seq);
const theirs = () => [...S.asks.values()].filter(a => a.agent !== S.me && OPEN.includes(a.state)).sort((a, b) => (b.state === 'stuck') - (a.state === 'stuck') || a.seq - b.seq);
const srcOf = a => S.msgs.get(a.seq) || a;
async function answer(a, text, card) {
  try { await api('POST', '/api/messages', {to: [], body: text, reply_to: a.seq, kind: 'result'}); } catch (e) { card.append(h('p.bad', {role: 'alert'}, e.message)); }
}
function drawSide() {
  // Don't redraw under someone's typing: an answer half written stays put.
  const typing = $('side').contains(document.activeElement) && document.activeElement.localName === 'textarea' && document.activeElement.value;
  const me = mine(), them = theirs();
  for (const [id, n] of [['n-you', me.length], ['n-work', them.length]]) { $(id).textContent = n; $(id).hidden = !n; }
  document.title = me.length ? `(${me.length}) Lairiat` : 'Lairiat';
  if (typing) return;
  const cards = me.map(a => {
    const m = srcOf(a), box = h('textarea', {rows: 2, 'aria-label': 'Your answer', placeholder: 'Your answer'});
    const card = h('div.card.ask', {}, h('div.who', {}, h('strong', {}, label(m.sender)), m.project ? h('span', {}, m.project) : null, h('span.at', {}, tick(a.created))), rich(m.body),
      m.options?.length ? h('div.row', {}, m.options.map(o => h('button', {type: 'button', onclick: () => answer(a, o, card)}, o))) : null,
      box, h('div.row', {}, h('button.go', {type: 'button', onclick: () => box.value.trim() ? answer(a, box.value, card) : box.focus()}, 'Answer'),
        h('button', {type: 'button', onclick: () => move(a, 'done')}, 'No answer needed')));
    return card;
  });
  $('side').replaceChildren(h('h2', {}, 'Needs you'), ...(cards.length ? cards : [h('p.none', {}, 'Nothing is waiting for you.')]),
    h('h2', {}, 'With the agents'), ...(them.length ? them.map(a => h('button.line', {type: 'button', onclick: () => jump(a.seq)},
      h('span', {}, short(srcOf(a).body, 80)), h('em', {}, tick(a.state === 'working' ? a.claimed : a.created)),
      h(`em.${a.state}`, {}, h('b', {}, `${label(a.agent)}: ${{waiting: 'waiting', seen: 'handed over', working: 'working', stuck: 'stuck'}[a.state]}`)))) : [h('p.none', {}, 'No open requests.')]));
}
async function move(a, to) { try { await api('POST', `/api/requests/${a.seq}/${to}`, {agent: a.agent}); } catch (e) { oops(e); } }
async function drawWork() {
  let done = [];
  try { done = (await api('GET', '/api/requests?all=1')).requests.filter(a => a.state === 'done').reverse().slice(0, 12); } catch {}
  if (S.view !== 'work') return;
  const them = theirs(), col = (name, items, none) => h('div', {}, h('h3', {}, name, h('span', {}, items.length || '')), items.length ? items.map(a => {
    const m = srcOf(a);
    return h('div.card', {}, h('div.who', {}, h('strong', {}, label(a.agent)), m.project ? h('span', {}, m.project) : null,
      h('span.at', {}, a.state === 'done' ? `in ${span(a.closed - a.created)}` : tick(a.state === 'working' ? a.claimed : a.created))), rich(short(m.body, 220)),
      a.note && a.state !== 'done' ? h('p', {class: a.state === 'stuck' ? 'bad' : 'none'}, a.note) : null,
      h('div.row', {}, h('button', {type: 'button', onclick: () => jump(a.seq)}, 'Open'), a.state === 'stuck' || a.state === 'working' ? h('button', {type: 'button', onclick: () => move(a, 'release')}, 'Try again') : null,
        a.state !== 'done' ? h('button', {type: 'button', onclick: () => move(a, 'drop')}, 'Drop') : null));
  }) : h('p.none', {}, none));
  $('work').replaceChildren(h('h2', {}, 'Requests'), h('div', {id: 'board'}, col('Waiting', them.filter(a => a.state === 'waiting' || a.state === 'seen'), 'Nothing is waiting.'),
    col('Being worked on', them.filter(a => a.state === 'working'), 'Nobody is on anything.'), col('Stuck', them.filter(a => a.state === 'stuck'), 'Nothing is stuck.'), col('Answered', done, 'No answers yet.')));
}

/* ---- memory ---- */
async function openPage(path) {
  try { S.page = path ? await api('GET', `/api/memory/${encodeURIComponent(path)}`) : {path: '', version: 0, body: ''}; S.edit = !path; } catch (e) { S.page = null; }
  drawMemory();
}
function drawMemory() {
  const p = S.page, side = h('div', {}, h('ul', {}, S.pages.map(x => h('li', {}, h('button', {type: 'button', 'aria-current': p?.path === x.path, onclick: () => openPage(x.path)}, x.path, h('small', {}, x.first))))),
    h('div.row', {}, h('button', {type: 'button', onclick: () => openPage('')}, 'New page')));
  let page = h('p.none', {}, S.pages.length ? 'Pick a page to read it.' : 'Lasting facts and decisions go here, one subject to a page. Every agent can read them, and each change keeps the version before it.');
  if (p && !S.edit) page = h('div', {id: 'page'}, h('h2', {}, p.path), h('p.none', {}, `Version ${p.version}, by ${label(p.by)}, ${new Date(p.at).toLocaleString()}`), rich(p.body),
    h('div.row', {}, h('button', {type: 'button', onclick: () => { S.edit = true; drawMemory(); }}, 'Edit')));
  else if (p) {
    const name = h('input', {placeholder: 'Name, like projects/website', 'aria-label': 'Page name', value: p.path, readonly: !!p.version}), text = h('textarea', {'aria-label': 'Page text'}), say = h('p.bad', {role: 'alert'});
    text.value = p.draft ?? p.body;
    page = h('div', {id: 'page'}, name, text, say, h('div.row', {}, h('button.go', {type: 'button', onclick: async () => {
      try { S.page = await api('PUT', `/api/memory/${encodeURIComponent(name.value.trim())}`, {body: text.value, if_version: p.version}); S.edit = false; drawMemory(); }
      catch (e) { say.textContent = e.status === 409 ? `${e.message} Your text is still here; saving again replaces version ${e.data.version}.` : e.message; if (e.status === 409) p.version = e.data.version; }
    }}, 'Save'), h('button', {type: 'button', onclick: () => { S.edit = false; if (!p.version) S.page = null; drawMemory(); }}, 'Cancel')));
  }
  $('memory').replaceChildren(h('h2', {}, 'Shared memory'), h('div', {id: 'pages'}, side, page));
}

/* ---- views and live updates ---- */
function show(v) {
  document.body.classList.toggle('you', v === 'side'); S.view = v;
  for (const b of $('tabs').children) b.setAttribute('aria-selected', b.getAttribute('aria-controls') === v);
  if (v !== 'side') for (const s of ['talk', 'work', 'memory', 'agents']) $(s).hidden = s !== v;
  if (v === 'talk' && S.newer) toEnd();
  ({work: drawWork, memory: drawMemory, agents: drawAgents}[v] || (() => {}))();
}
let later = 0;
function settle() {      // several events in one instant cost one redraw
  if (later) return;
  later = requestAnimationFrame(() => {
    later = 0; drawCrew(); drawSide();
    if (S.view === 'work') drawWork();
    if (S.view === 'agents' && !$('agents').querySelector('.carry:not([hidden])')) drawAgents();
  });
}
function link(text, bad) { $('link').textContent = text; $('link').classList.toggle('bad', !!bad); }
const HEAR = {
  message: m => { addMsg(m); settle(); },
  ask: a => { const k = `${a.seq}:${a.agent}`, old = S.asks.get(k); S.asks.set(k, {...old, ...a}); redrawMsg(a.seq); settle();
    if (a.agent === S.me && a.state === 'waiting' && !old) nudge(a); },
  agent: a => { const x = S.agents.get(a.name); if (!x) return; const was = condition(x) + x.found; Object.assign(x, a); if (condition(x) + x.found !== was || a.last_run) settle(); },
  memory: async () => { try { S.pages = (await api('GET', '/api/memory')).pages; } catch {} if (S.view === 'memory' && !S.edit) drawMemory(); },
  setting: s => { if (s.k === 'paused') { S.paused = $('pause').checked = s.v; settle(); } },
  reload: () => start(),
};
function nudge(a) {
  if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
    const n = new Notification(`${label(srcOf(a).sender)} needs you`, {body: short(srcOf(a).body, 140), tag: `ask${a.seq}`}); n.onclick = () => { window.focus(); show('talk'); };
  }
}
let es;
async function start() {
  let d;
  try { d = await api('GET', '/api/bootstrap'); } catch (e) { link(e.message, true); return void setTimeout(start, 2000); }
  S.agents = new Map(d.agents.map(a => [a.name, a])); S.msgs = new Map(d.messages.map(m => [m.seq, m]));
  S.asks = new Map(d.requests.map(a => [`${a.seq}:${a.agent}`, a])); S.pages = d.memory; S.me = d.me; S.label = d.operator_label; S.paused = $('pause').checked = d.paused; S.bridge = d.bridge;
  S.projects = [...new Set([...d.projects, ...d.messages.map(m => m.project)].filter(Boolean))];
  if (!S.ready) {
    try { S.to = new Set(JSON.parse(localStorage.getItem('lairiat-to') || '[]').filter(n => S.agents.has(n))); $('text').value = localStorage.getItem('lairiat-draft') || ''; } catch {}
    if (!S.to.size && S.agents.size) S.to.add(S.agents.keys().next().value);
    S.ready = true;
  }
  // Closed requests aren't in the first load; fetch them so old messages keep their "answered in" line.
  try { for (const a of (await api('GET', '/api/requests?all=1')).requests) if (!S.asks.has(`${a.seq}:${a.agent}`)) S.asks.set(`${a.seq}:${a.agent}`, a); } catch {}
  drawTo(); drawProjects(); drawCrew(); drawFeed(); drawSide(); if (S.view !== 'talk') show(S.view);
  es?.close(); es = new EventSource(`/api/events?since=${d.epoch}.${d.tick}`);
  es.onopen = () => link('Live');
  es.onerror = () => { link('Lost the hub, trying again', true); if (es.readyState === 2) setTimeout(start, 2000); };
  for (const [k, fn] of Object.entries(HEAR)) es.addEventListener(k, e => fn(JSON.parse(e.data)));
}

/* ---- wiring ---- */
$('say').addEventListener('submit', send);
$('text').addEventListener('keydown', e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) send(e); });
$('text').addEventListener('input', saveDraft);
$('re-x').addEventListener('click', unreply);
$('fresh').addEventListener('click', toEnd);
$('feed').addEventListener('scroll', () => { if (S.newer && nearEnd()) { S.newer = 0; $('fresh').hidden = true; } }, {passive: true});
$('older').addEventListener('click', () => older().catch(oops));
$('only').addEventListener('change', e => { S.only = e.target.value; drawFeed(); });
$('clear').addEventListener('click', () => { S.q = S.only = S.who = $('find').value = $('only').value = ''; S.found = null; drawFeed(); drawCrew(); });
let wait;
$('find').addEventListener('input', () => { clearTimeout(wait); wait = setTimeout(async () => {
  const q = S.q = $('find').value.trim();
  try { const r = q ? (await api('GET', `/api/messages?limit=200&q=${encodeURIComponent(q)}`)).messages : null; if (q === S.q) { S.found = r; drawFeed(); } } catch (e) { oops(e); }
}, 150); });
$('pause').addEventListener('change', async e => { try { await api('POST', '/api/settings', {paused: e.target.checked}); } catch (x) { e.target.checked = !e.target.checked; oops(x); } });
$('tabs').addEventListener('click', e => { const b = e.target.closest('button'); if (b) show(b.getAttribute('aria-controls')); });
document.addEventListener('keydown', e => {
  if (e.target.matches('input,textarea,select') || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === '/') { e.preventDefault(); show('talk'); $('find').focus(); } else if (e.key === 'n') { e.preventDefault(); show('talk'); $('text').focus(); }
});
setInterval(() => { if (!document.hidden) { for (const t of document.querySelectorAll('time[data-since]')) t.textContent = span(Date.now() - +t.dataset.since); } }, 1000);
setInterval(() => S.ready && drawCrew(), 15000);
start();
}
