'use strict';
{
const $ = id => document.getElementById(id);
const S = {agents: new Map(), msgs: new Map(), asks: new Map(), pages: [], projects: [], me: 'you', label: 'You', view: 'talk',
  to: new Set(), re: null, only: '', who: '', q: '', found: null, newer: 0, page: null, bridge: '', waiting: [], files: [], where: '', setup: null, writing: new Map(), began: 0, wanted: new Set(), work: new Map(), own: '', phone: {}, breaker: {agents: {}, held: {}, rules: [], always: []}, log: null, logGroup: ''};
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
// "claude/website" is one open session of Claude; "claude" is whichever one takes it.
const full = key => { const [n, seat] = key.split('/'); return label(n) + (seat ? ` · ${seat}` : ''); };
const toNames = m => m.targets.map(t => full((m.seats || []).find(s => s.split('/')[0] === t) || t)).join(', ');
const fromName = m => full(m.sender + (m.seat ? `/${m.seat}` : ''));
const seatsOf = n => S.agents.get(n)?.seats || [];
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
// Why a request is still waiting, and the one press that moves it on. An agent that isn't answering must never look like one that is.
function holdup(a) {
  const x = S.agents.get(a.agent), line = x?.line, n = label(a.agent); if (!x) return null;
  const btn = (text, fn) => h('button.fix', {type: 'button', onclick: async e => { const b = e.target; b.disabled = true; oops(); try { await fn(b); } catch (err) { oops(err); } b.disabled = false; }}, text);
  const again = (text, seat) => btn(text, () => { S.wanted.add(a.seq); return api('POST', `/api/requests/${a.seq}/any`, {agent: a.agent, seat}); });
  const any = () => again(`Let any ${n} answer`), details = () => btn('Copy details', async b => copy((await api('GET', `/api/details?agent=${a.agent}`)).text, b));
  if (S.breaker.all || S.breaker.agents[a.agent]) return ['Lairiat has stopped it. Reset it at the top of this page first.'];
  const sessions = () => seatsOf(a.agent).slice(0, 2).map(s => again(`Give it to your open session ${s.name}`, s.name));
  if (a.state === 'stuck') return line ? [again('Try again'), details()] : [again('Try again')];
  if (a.state === 'working') return line && a.taker && !['live', 'work'].includes(a.taker) ? [`Your open ${n} session ${a.taker} took it, and may be waiting for an OK in its own window.`, line.on ? again('Answer it here instead') : null] : null;
  const w = a.work && S.work.get(a.agent);
  if (w && !w.on) return [`Work mode is off for ${n}.`, btn('See Code', async () => show('code')), btn('Drop', () => api('POST', `/api/requests/${a.seq}/drop`, {agent: a.agent}))];
  if (a.created < Math.max(S.began, S.breaker.held.all || 0, S.breaker.held[a.agent] || 0) && ['ready', 'answering', 'starting'].includes((w || line)?.state) && !a.seat && !S.wanted.has(a.seq)) return ['Sent before Lairiat last started or was reset, so it’s on hold.', again('Answer it now'), btn('Drop', () => api('POST', `/api/requests/${a.seq}/drop`, {agent: a.agent}))];
  if (a.seat) { const s = seatsOf(a.agent).find(s => s.name === a.seat); return s?.live ? null : [s ? `${a.seat} is busy or idle, and looks here when it finishes its turn.` : `No open ${n} session is called ${a.seat}.`, any()]; }
  if (w) return {starting: [`Opening ${n} in its own copy.`], paused: ['Replies are paused.', btn('Resume', () => api('POST', '/api/settings', {paused: false}))], missing: [`${n}’s program isn’t installed here.`],
    signin: [`${n} needs you to sign in once.`], failed: [`${n} couldn’t start work: ${w.why}`, again('Try again')]}[w.state] || (w.ask ? [`${n} is on other work first.`] : null);
  if (!line) return x.wake || x.live ? null : [`${n} isn’t listening, and waking it is off.`, btn('See Agents', async () => show('agents'))];
  return {off: () => [`Live replies are off for ${n}, so only an open session can answer.`, btn('Turn on', () => api('POST', '/api/settings', {live: {[a.agent]: true}}))],
    missing: () => S.setup?.agents[a.agent]?.installing ? [`Installing ${n}’s program.`] : [`The “${line.program}” program isn’t installed here, so ${n} can’t answer.`, btn('Set it up', async () => { await loadSetup(); openSetup(); }), ...sessions()],
    starting: () => [`Opening ${n}.`],
    signin: () => [`${n} needs you to sign in once.`, S.setup?.can_open ? btn('Open it to sign in', () => api('POST', '/api/open', {agent: a.agent})) : `Run “${line.program}” in a terminal.`, btn('Try again', () => api('POST', '/api/retry', {agent: a.agent})), ...sessions()],
    failed: () => [`${n} couldn’t start: ${line.why}`, btn('Try again', () => api('POST', '/api/retry', {agent: a.agent})), details(), ...sessions()],
    paused: () => ['Replies are paused.', btn('Resume', () => api('POST', '/api/settings', {paused: false}))],
    answering: () => [`${n} is on another request first.`], ready: () => [`Agents have asked ${n} a lot this hour, so this one waits its turn.`]}[line.state]?.() || null;
}
const secs = ms => `${(ms / 1000).toFixed(ms < 9950 ? 1 : 0)}s`;
const modelName = s => { const m = s.match(/^claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?![\d])/); return m ? `${m[1][0].toUpperCase()}${m[1].slice(1)} ${m[2]}${m[3] ? `.${m[3]}` : ''}` : s; };
function speed(t) {      // the one number worth reading when an answer felt slow: whose seconds they were
  return h('span', {title: 'Counted from when the agent got your message'}, `${t.wait > 2000 ? `waited ${span(t.wait)}, then ` : ''}first words in ${secs(t.first)}, done in ${secs(t.total)}${t.model ? `, ${modelName(t.model)}` : ''}`);
}
// The first version counted from when the message was sent, so one that had been waiting looked like an hour of thinking.
const fair = t => t && t.wait == null ? {wait: t.hub, first: Math.max(0, t.first - t.hub), total: Math.max(0, t.total - t.hub)} : t;
function slowly(a, x, last) {
  const n = label(a.agent), b = (text, fn) => h('button.fix', {type: 'button', onclick: async e => { try { await fn(e.target); } catch (err) { oops(err); } }}, text);
  return h('div.slow', {}, h('p', {}, last === 'no sign yet' ? `No sign from ${n} yet. If that goes on, Lairiat starts it afresh by itself, once.` : `No words yet, but ${n} is running. Its last sign was “${last}”.`),
    h('div.row', {}, b('Try again', () => api('POST', `/api/requests/${a.seq}/any`, {agent: a.agent})), b('Stop', () => api('POST', `/api/requests/${a.seq}/drop`, {agent: a.agent})),
      b('Copy details', async t => copy((await api('GET', `/api/details?agent=${a.agent}`)).text, t))));
}
function drawWriting() {
  const keep = new Set(), stick = nearEnd();
  for (const a of S.asks.values()) {
    const x = S.agents.get(a.agent), w = a.taker === 'work' && S.work.get(a.agent); if (!x?.line || a.state !== 'working' || !(w || a.taker === 'live') || S.found) continue;
    const m = S.msgs.get(a.seq), k = `w${a.seq}-${a.agent}`, text = S.writing.get(k) || ''; if (!m || !shown(m)) continue;
    keep.add(k); let n = $(k);
    if (!n) $('log').append(n = h('article.msg.writing', {id: k, 'data-day': dayKey(Date.now())}, loop(a.agent, 'busy'), h('div', {}, h('div.who', {}, h('strong', {}, label(a.agent)),
      h('span', {}, w ? 'working on code ' : S.agents.has(m.sender) ? `answering ${label(m.sender)} ` : 'answering '), h('time.at', {'data-since': a.claimed}, span(Date.now() - a.claimed)),
      S.agents.has(m.sender) && !w ? h('button.quiet', {type: 'button', title: 'Ends this exchange between them until you write again', onclick: () => api('POST', `/api/requests/${a.seq}/drop`, {agent: a.agent}).catch(oops)}, 'Stop them') : null), h('div.text'))));
    if (w) { const k2 = `${text.length} ${w.doing} ${w.waiting.map(c => c.id)}`;
      if (n.dataset.n !== k2) { n.dataset.n = k2; n.lastElementChild.lastElementChild.replaceWith(h('div', {}, text ? rich(text) : null, h('p.none', {}, w.doing || 'Thinking'), w.waiting.map(c => okCard(a.agent, c)), h('div.row', {}, press('Stop', () => api('POST', '/api/work/stop', {agent: a.agent}))))); } continue; }
    const shows = text ? String(text.length) : x.line.slow || (Date.now() - a.claimed > 16000 ? 'no sign yet' : 'thinking');
    if (n.dataset.n !== shows) { n.dataset.n = shows; n.lastElementChild.lastElementChild.replaceWith(text ? rich(text) : shows === 'thinking' ? h('p.none', {}, 'Thinking') : slowly(a, x, shows)); }
  }
  for (const n of document.querySelectorAll('.writing')) if (!keep.has(n.id)) { S.writing.delete(n.id); n.remove(); }
  if (stick && keep.size && S.view === 'talk') $('feed').scrollTop = $('feed').scrollHeight;
}
const asksOf = seq => [...S.asks.values()].filter(a => a.seq === seq);
function track(a) {
  const n = full(a.agent + (a.seat ? `/${a.seat}` : '')), say = {
    waiting: [h('b', {}, `${n}: waiting `), tick(a.created)],
    seen: [h('b', {}, `${n}: handed over `), tick(a.seen || a.created)],
    working: [h('b', {}, `${n}: working `), tick(a.claimed || a.created)],
    done: [h('b', {}, `${n} answered `), `in ${span(a.closed - (a.claimed || a.created))}`, a.claimed - a.created > 2000 ? `, after waiting ${span(a.claimed - a.created)}` : ''],
    stuck: [h('b', {}, `${n} is stuck. `), a.note || ''], dropped: [`${n}: dropped`]}[a.state];
  return h(`span.${a.state}`, {title: a.state === 'waiting' ? a.note : null}, say, ['waiting', 'working', 'stuck'].includes(a.state) && a.agent !== S.me ? h('span.why', {}, holdup(a)) : null);
}
function msgNode(m) {
  const re = m.reply_to && S.msgs.get(m.reply_to), text = rich(m.body), asks = asksOf(m.seq);
  const n = h('article.msg', {id: `m${m.seq}`, 'data-day': dayKey(m.at)}, loop(m.sender), h('div', {},
    h('div.who', {}, h('strong', {}, fromName(m)), m.targets.length ? h('span', {}, `to ${toNames(m)}`) : null,
      m.audience && m.audience !== '*' && m.sender !== 'hub' ? h('span', {title: 'The other agents can’t read this'}, 'private') : null, m.project ? h('span', {}, m.project) : null, m.door === 'carried' ? h('span', {}, 'pasted in by hand') : null, m.took ? speed(fair(m.took)) : null,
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
  $('clear').hidden = !(S.q || S.only || S.who); drawWriting();
  if (end) toEnd();
}
function addMsg(m) {
  if (S.msgs.has(m.seq)) return;
  S.msgs.set(m.seq, m); addProject(m.project);
  if (S.found || !shown(m)) return;
  $(`w${m.reply_to}-${m.sender}`)?.remove();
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
  S.re = m.seq; S.to = new Set((m.sender === S.me ? m.targets.map(t => (m.seats || []).find(s => s.split('/')[0] === t) || t)
    : [m.sender + (m.seat ? `/${m.seat}` : '')]).filter(k => S.agents.has(k.split('/')[0])));
  $('re').hidden = false; $('re').firstElementChild.textContent = `Replying to ${fromName(m)}: ${short(m.body, 70)}`; drawTo(); $('text').focus();
}
function unreply() { S.re = null; $('re').hidden = true; }
function drawTo() {
  const chip = (key, text, title) => h('button', {type: 'button', 'data-key': key, 'aria-pressed': S.to.has(key), title, onclick: () => { pick(key, !S.to.has(key)); }}, text);
  drawMay(); $('to').replaceChildren(...[...S.agents.values()].flatMap(a => {
    const open = seatsOf(a.name).map(s => s.name), chosen = [...S.to].find(k => k.startsWith(a.name + '/'))?.split('/')[1];
    const show = open.length > 1 ? open : [];
    if (chosen && !show.includes(chosen)) show.push(chosen);
    return [chip(a.name, show.length ? `Any ${a.label}` : a.label, show.length ? `Whichever ${a.label} takes it first` : null),
      ...show.map(s => chip(`${a.name}/${s}`, `${a.label} · ${s}`, open.includes(s) ? seatsOf(a.name).find(x => x.name === s).where : 'Not open now. It waits until a session with this name opens.'))];
  }));
}
// One message goes to one session of an agent, so picking another replaces it.
function pick(key, on = true) {
  for (const k of [...S.to]) if (k.split('/')[0] === key.split('/')[0]) S.to.delete(k);
  if (on) S.to.add(key);
  for (const b of $('to').children) b.setAttribute('aria-pressed', S.to.has(b.dataset.key));
  if (key.includes('/')) { drawTo(); if (on) [...$('to').children].find(b => b.dataset.key === key)?.focus(); }
  remember(); drawMay();
}
const workers = () => [...S.to].filter(k => S.work.get(k)?.on).map(label);
function drawMay() { $('private-box').hidden = !S.to.size || new Set([...S.to].map(k => k.split('/')[0])).size >= S.agents.size; if ($('private-box').hidden) $('private').checked = false; const w = workers(); $('may-box').hidden = !w.length; $('may-box').title = w.length ? `${w.join(' and ')} can change files in a copy of the project, and asks you before each command` : ''; }
function mention() {          // "@claude/website " in the text picks that session
  const m = $('text').value.slice(0, $('text').selectionStart).match(/(?:^|\s)@([a-z][\w-]*)(?:\/([\w.-]+))?\s$/i); if (!m) return;
  const [n, seat] = [m[1].toLowerCase(), m[2]?.toLowerCase()];
  if (S.agents.has(n) && (!seat || seatsOf(n).some(s => s.name === seat))) pick(seat ? `${n}/${seat}` : n);
}
function remember() { try { localStorage.setItem('lairiat-to', JSON.stringify([...S.to])); } catch {} }
function saveDraft() { try { localStorage.setItem('lairiat-draft', $('text').value); } catch {} }
// Enter presses the box's own button, and Shift+Enter starts a new line. A note is written over many lines, so its box doesn't use this.
function enterSends(box, button) {
  box.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.shiftKey || e.altKey || e.isComposing || e.keyCode === 229) return;      // 229: an input method is still putting a word together
    e.preventDefault();
    if (!e.repeat && box.value.trim() && !button.disabled) button.click();
  });
  box.setAttribute('enterkeyhint', 'send'); return box;
}
async function send(e) {
  e?.preventDefault(); if ($('go').disabled) return; oops();
  const body = $('text').value.trim(); if (!body) return $('text').focus();
  if ($('need').checked && !S.to.size) return oops(new Error('Pick who should answer, or turn off “Needs an answer”.'));
  $('go').disabled = true;
  S.sending = S.sending?.body === body ? S.sending : {body, id: crypto.randomUUID()};      // a retry is the same message, not a second one
  try {
    addMsg(await api('POST', '/api/messages', {to: [...S.to], body, kind: $('need').checked ? 'ask' : 'message', project: $('project').value.trim(),
      reply_to: S.re, client_id: S.sending.id, work: $('need').checked && $('may').checked && workers().length > 0, private: $('private').checked}));
    if ($('text').value.trim() === body) $('text').value = '';      // what was typed since stays
    S.sending = null; $('private').checked = false; saveDraft(); unreply(); toEnd(); $('tidied').hidden = true;
  } catch (err) { oops(err); }
  $('go').disabled = false; $('text').focus();
}
// Puts the cleaned-up words in the box and leaves the sending to the person.
async function titan() {
  const was = $('text').value, b = $('titan'); if (!was.trim()) return $('text').focus();
  oops(); $('tidied').hidden = true; b.disabled = true; b.textContent = 'Titan is on it';
  try {
    const r = await api('POST', '/api/titan', {text: was, to: [...S.to]});
    const put = t => { $('text').value = t; $('text').dispatchEvent(new Event('input')); $('text').focus(); };
    const use = () => { put(r.text); $('tidied').replaceChildren(h('span', {}, 'Titan cleaned this up. Read it before you send it.'), h('button.quiet', {type: 'button', onclick: () => { put(was); $('tidied').hidden = true; }}, 'Put mine back'),
      r.lost.length ? h('p.bad', {}, `This was in yours and isn’t in it: ${r.lost.join(', ')}.`) : ''); };
    if (r.same) $('tidied').replaceChildren(h('span', {}, 'Titan says it’s clear as it is.'));
    else if ($('text').value === was) use();
    else $('tidied').replaceChildren(h('span', {}, 'You went on writing, so your words stayed.'), h('button.quiet', {type: 'button', onclick: use}, 'Use Titan’s'));
    $('tidied').hidden = false;
  } catch (e) { oops(e); }
  b.disabled = false; b.textContent = 'Titan';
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
const busy = a => a.running || a.line?.state === 'answering' || [...S.asks.values()].some(x => x.agent === a.name && x.state === 'working');
const mood = a => busy(a) ? 'busy' : a.line?.state === 'ready' || live(a) ? 'live' : '';
function condition(a) {
  const l = a.line, open = seatsOf(a.name).length;
  if (l && l.state !== 'off') return {missing: open ? 'Open, can’t answer live' : 'Not installed', starting: 'Opening', ready: 'Ready', answering: 'Answering', signin: 'Needs you to sign in', failed: 'Couldn’t start', paused: 'Paused', tripped: 'Stopped'}[l.state];
  if (l) return open ? 'Live replies off' : 'Off';
  return busy(a) ? 'Working' : a.live ? 'Listening' : live(a) ? 'Connected' : a.wake ? (S.paused ? 'Asleep, wake-ups paused' : 'Asleep, wakes when asked') : 'Asleep';
}
function drawCrew() {
  $('crew').replaceChildren(...[...S.agents.values()].map(a => h('li', {}, h('button.agent', {type: 'button', 'aria-pressed': S.who === a.name,
    title: `Show only messages with ${a.label}`, onclick: () => { S.who = S.who === a.name ? '' : a.name; show('talk'); drawCrew(); drawFeed(); }},
    loop(a.name, mood(a)), h('span', {}, a.label, h('small', {}, condition(a)))),
    seatsOf(a.name).map(s => h('button.seat', {type: 'button', title: `Write to this session. ${s.where}`, onclick: () => { show('talk'); pick(`${a.name}/${s.name}`); $('text').focus(); }},
      h('i', {class: s.live ? 'on' : null}), s.name)),
    nextStep(a.name, true))));
}

/* ---- setup: install, connect ---- */
async function loadSetup() { try { S.setup = await api('GET', '/api/setup'); } catch {} }
async function setUp(path, body, say) {
  if (say) say.textContent = '';
  try { S.setup = await api('POST', path, body); } catch (e) { await loadSetup(); drawSetup(); if (S.view === 'agents') await drawAgents(); S.trouble = {...S.trouble, [body.agent]: e.message}; drawSetup(); if (S.view === 'agents') await drawAgents(); return drawCrew(); }
  if (S.trouble) delete S.trouble[body.agent];
  drawCrew(); drawSetup(); if (S.view === 'agents') drawAgents();
}
const missing = p => p && !p.found && p.connected === 'missing';
function nextStep(n, small) {        // the one thing left to do for this agent, as a button
  const p = S.setup?.agents[n]; if (!p) return null;
  const go = (text, fn) => h(small ? 'button.step' : 'button.go', {type: 'button', onclick: e => { e.target.disabled = true; fn(); }}, text);
  if (p.installing) return h(small ? 'span.step' : 'p', {}, small ? 'Installing' : `Installing ${p.label}. This can take a few minutes.`);
  if (small && p.found && S.setup.can_open && S.agents.get(n)?.line?.state === 'signin') return go('Sign in', () => setUp('/api/open', {agent: n}));
  if (p.connected === 'off' && (p.found || !small)) return go('Connect', () => { if (small) { show('agents'); } setUp('/api/setup', {agent: n, on: true}); });
  if (small ? !p.found : missing(p)) return go(small ? 'Install' : 'Download and install', () => { if (small) { openSetup(); drawCrew(); } else setUp('/api/install', {agent: n}); });
  return null;
}
function setupPart(n) {
  const p = S.setup?.agents[n]; if (!p) return null;
  const say = S.trouble?.[n] || p.failed || (!['on', 'off', 'missing', ''].includes(p.connected) ? p.connected : '');
  const lines = [], row = h('div.row', {}, nextStep(n));
  const source = `Runs ${p.maker}’s own installer: `;
  if (p.connected === 'on') {
    lines.push(h('p', {}, h('b', {}, 'Connected. '), `Sessions you open in ${p.label} can use the hub, and you can write to one by its name.${seatsOf(n).length ? '' : ' Close and reopen any that were open before you connected.'}`));
    row.append(h('button', {type: 'button', onclick: () => setUp('/api/setup', {agent: n, on: false})}, 'Disconnect'));
  } else if (p.connected === 'off') lines.push(h('p', {}, `${S.agents.get(n)?.line ? 'Live replies don’t need this. It’s for sessions you open yourself. ' : ''}Connecting adds Lairiat to ${p.label}’s settings${n === 'claude' ? ', and has it check for requests as it starts and before it goes idle' : ''}. Disconnect takes it out again.`));
  if (!p.found && !p.installing) {
    lines.push(h('p', {}, h('b', {}, `The “${p.program}” program isn’t installed on this Windows account. `.replace('Windows account', S.setup.can_open ? 'Windows account' : 'account')),
      p.connected === 'missing' ? '' : `Sessions you open in the ${p.label.split(' ')[0]} app can still connect. Lairiat needs the program to answer you live.`));
    if (!missing(p)) row.append(h('button', {type: 'button', onclick: () => setUp('/api/install', {agent: n})}, 'Download and install'));
    lines.push(h('p', {}, source, h('code', {}, p.command)));
  }
  if (p.found && S.setup.can_open && !seatsOf(n).length) row.append(h('button', {type: 'button', title: 'Opens it in a window of its own', onclick: () => setUp('/api/open', {agent: n})}, `Open ${p.label} to sign in`));
  return h('div.setup', {}, lines, say ? h('p.bad', {role: 'alert'}, say) : null, row.children.length ? row : null);
}
function drawSetup() {
  if (!$('setup').hasAttribute('open') || !S.setup) return;
  const rows = Object.entries(S.setup.agents), ready = rows.every(([, p]) => p.found && p.connected === 'on');
  $('setup').replaceChildren(h('h2', {}, ready ? 'Your agents are set up' : 'Set up your agents'),
    h('p', {}, ready ? 'Every program is installed, and each agent answers live once it’s signed in.' : 'Lairiat looked for each agent’s program on this computer. Nothing is installed or changed until you press its button.'),
    ...rows.map(([n, p]) => h('section', {}, loop(n), h('div', {}, h('h3', {}, p.label), setupPart(n),
      !p.found && !p.skip && !p.installing ? h('button.quiet', {type: 'button', onclick: () => setUp('/api/skip', {agent: n})}, `Don’t ask about ${p.label} again`) : null))),
    h('div.row', {}, h('button', {type: 'button', onclick: closeSetup}, ready ? 'Done' : 'Close')));
}
function openSetup() { const d = $('setup'); if (!d.hasAttribute('open')) d.showModal ? d.showModal() : d.setAttribute('open', ''); drawSetup(); }
function closeSetup() { const d = $('setup'); d.close ? d.close() : d.removeAttribute('open'); }
const MODES = {claude: ['Fast: a light model', 'Full: the latest Opus'], gemini: ['Fast: low effort', 'Full: your usual Gemini settings'], grok: ['Fast: low effort', 'Full: Grok’s usual effort']};
function liveRow(a, say) {
  const box = h('input', {type: 'checkbox'}), set = async (b, el) => { say.textContent = ''; try { await api('POST', '/api/settings', b); } catch (e) { say.textContent = e.message; drawAgents(); } };
  box.checked = a.line.on; box.addEventListener('change', () => set({live: {[a.name]: box.checked}}));
  const mode = h('select', {'aria-label': `How ${a.label} answers`}, ['fast', 'full'].map((m, i) => h('option', {value: m}, (MODES[a.name] || ['Fast', 'Full'])[i])));
  mode.value = a.line.mode; mode.addEventListener('change', () => set({mode: {[a.name]: mode.value}}));
  return h('div.liverow', {}, h('label.switch', {}, box, h('i'), 'Live replies'), a.line.on ? mode : null);
}
const middle = xs => xs.sort((x, y) => x - y)[Math.floor(xs.length / 2)];
async function drawAgents() {
  let all = [...S.asks.values()];
  try { all = (await api('GET', '/api/requests?all=1')).requests; } catch {}
  if (S.view !== 'agents') return;
  const cards = [...S.agents.values()].map(a => {
    const took = all.filter(x => x.agent === a.name && x.state === 'done').map(x => x.closed - x.created).sort((x, y) => x - y);
    const waiting = all.filter(x => x.agent === a.name && OPEN.includes(x.state));
    const quick = [...S.msgs.values()].filter(m => m.sender === a.name && m.took).slice(-20).map(m => fair(m.took));
    const paste = h('textarea', {rows: 4, 'aria-label': `Answer from ${a.label}`, placeholder: `Paste ${a.label}’s answer`});
    const say = h('p.bad', {role: 'alert'});
    const post = h('button.go', {type: 'button', onclick: async () => {
      post.disabled = true;
      try { await api('POST', '/api/messages', {as: a.name, to: [], body: paste.value, reply_to: waiting[0].seq, kind: 'result'}); drawAgents(); } catch (e) { say.textContent = e.message; }
      post.disabled = false;
    }}, waiting[0] ? `Post as the answer to “${short(waiting[0].body, 40)}”` : 'Post');
    const carry = h('div.carry', {hidden: true}, enterSends(paste, post), h('div.row', {}, post), say);
    return h('div.crewcard', {}, loop(a.name, mood(a)), h('div', {}, h('h3', {}, a.label), h('p', {}, condition(a)),
      quick.length ? h('p', {}, 'First words usually in ', h('b', {}, secs(middle(quick.map(t => t.first)))), ', done in ', h('b', {}, secs(middle(quick.map(t => t.total)))), ', from when it got your message.') : null,
      a.line?.why && ['failed', 'signin'].includes(a.line.state) ? h('p.bad', {}, a.line.why) : null,
      a.line?.bare ? h('p.bad', {}, `${a.label} answers, but without Lairiat’s own tools, because it went silent while loading them. So it can’t ask the others or read the shared memory for now. “Test ${a.label}” checks them again.`) : null,
      a.line?.path ? h('p', {}, 'Uses ', h('code', {}, a.line.path), a.line.version ? `, ${a.line.version}` : '') : null,
      a.line?.test ? h('div.test', {}, a.line.test.lines.map(t => h('p', {}, t)), a.line.test.running ? h('p.none', {}, 'Testing') : null) : null,
      a.line?.on ? h('div.row', {}, h('button', {type: 'button', disabled: !!a.line.test?.running, title: 'Sends one short message on your plan, and a few more only if that fails', onclick: async e => { e.target.disabled = true; try { await api('POST', '/api/test', {agent: a.name}); } catch (x) { say.textContent = x.message; } }}, `Test ${a.label}`), h('button', {type: 'button', onclick: async e => { const b = e.target; try { copy((await api('GET', `/api/details?agent=${a.name}`)).text, b); } catch (x) { say.textContent = x.message; } }}, 'Copy details')) : null,
      a.line ? null : h('p', {}, took.length ? ['Usually answers in ', h('b', {}, span(took[Math.floor(took.length / 2)])), `, from ${took.length} request${took.length > 1 ? 's' : ''}`] : 'No answers yet'),
      a.line ? null : h('p', {class: a.program && !a.found ? 'bad' : null}, a.program ? (a.found ? `Lairiat can start “${a.program}” on this computer.` : S.setup?.agents[a.name] ? '' : `“${a.program}” isn’t installed on this account, so Lairiat can’t wake it.`) : 'No program set, so it can’t be woken.'),
      a.last_run ? h('p', {class: a.last_run.ok ? null : 'bad'}, a.last_run.ok ? `Last wake-up ${clock(a.last_run.at)}, ${a.last_run.seconds}s` : `Last wake-up failed: ${a.last_run.note}`) : null),
      a.line ? liveRow(a, say) : h('label.switch', {}, wakeBox(a, say), h('i'), 'Wake when asked'), a.line ? say : null, setupPart(a.name),
      seatsOf(a.name).length ? h('ul.seats', {}, seatsOf(a.name).map(s => h('li', {}, h('i', {class: s.live ? 'on' : null}), seatName(a, s, say), h('small', {}, s.where),
        h('button', {type: 'button', onclick: () => { show('talk'); pick(`${a.name}/${s.name}`); $('text').focus(); }}, 'Write to it')))) : null,
      waiting.length ? h('div.row', {}, h('button', {type: 'button', onclick: async e => { const b = e.target; try { copy((await api('GET', `/api/brief?agent=${a.name}`)).brief, b); } catch (x) { say.textContent = x.message; } }}, 'Copy its requests'),
        h('button', {type: 'button', onclick: () => { carry.hidden = !carry.hidden; if (!carry.hidden) paste.focus(); }}, 'Paste an answer')) : null, carry);
  });
  const ask = 'Notification' in window && Notification.permission === 'default' && h('div.row', {}, h('button', {type: 'button', onclick: async () => { await Notification.requestPermission(); drawAgents(); }}, 'Alert me on this computer when something needs me'));
  const win = S.setup?.at_sign_in, boot = h('input', {type: 'checkbox'});
  boot.checked = win === 'on'; boot.addEventListener('change', () => setUp('/api/setup', {agent: 'windows', on: boot.checked}));
  $('agents').replaceChildren(h('h2', {}, 'Agents'), win && win !== 'missing' ? h('label.switch', {}, boot, h('i'), 'Start Lairiat when I sign in to Windows') : '', h('p.none', {}, 'Live replies keep each agent’s own program open and signed in, so it answers right away. They use your plan’s limits, only when you ask something, and never an API key.'), h('div', {}, cards), ask || '', phoneBox(),
    h('p.none', {}, 'An agent that only works with files can use ', h('code', {}, S.bridge), '.'));
}
function phoneBox() {
  const p = S.phone, say = h('p.bad', {role: 'alert'}, p.last && !p.last.ok ? p.last.why : ''), box = h('input', {type: 'checkbox'});
  const send = async (b, el) => { say.textContent = ''; if (el) el.disabled = true; try { S.phone = await api('POST', '/api/phone', b); $('phone').replaceWith(phoneBox()); } catch (e) { say.textContent = e.message; box.checked = !!p.on; if (el) el.disabled = false; } };
  box.checked = !!p.on; box.addEventListener('change', () => send({on: box.checked}));
  return h('div', {id: 'phone'}, h('h2', {}, 'Phone'), h('label.switch', {}, box, h('i'), 'Buzz my phone when something needs me'),
    h('p.none', {}, 'Uses ntfy, a free app with no account. The alert passes through ntfy’s server and only ever says “Lairiat needs a reply”. You answer here, on this computer.'),
    p.on ? [h('ol', {}, h('li', {}, 'Install ', h('b', {}, 'ntfy'), ' on your phone, from Google Play or the App Store.'),
      h('li', {}, 'In it, tap ', h('b', {}, '+'), ' and type this code as the topic: ', h('code.code', {}, p.code)), h('li', {}, 'Press ', h('b', {}, 'Send a test'), ' here.')),
      h('p.none', {}, 'Keep the code to yourself: whoever has it gets the same buzz. “New code” makes the old one useless.'),
      h('div.row', {}, h('button.go', {type: 'button', onclick: e => send({test: true}, e.target)}, 'Send a test'), h('button', {type: 'button', onclick: e => copy(p.code, e.target)}, 'Copy the code'),
        h('button', {type: 'button', onclick: e => send({fresh: true}, e.target)}, 'New code')),
      p.last?.ok ? h('p', {}, `Last alert sent at ${clock(p.last.at)}.`) : null] : null, say);
}
function seatName(a, s, say) {
  const box = h('input', {value: s.name, maxlength: 24, 'aria-label': `Name of this ${a.label} session`});
  box.addEventListener('change', async () => { try { await api('POST', '/api/name', {agent: a.name, id: s.id, name: box.value}); box.blur(); } catch (e) { box.value = s.name; say.parentElement.hidden = false; say.textContent = e.message; } });
  box.addEventListener('keydown', e => { if (e.key === 'Enter') box.blur(); });
  return box;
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
  try { await api('POST', '/api/messages', {to: [], body: text, reply_to: a.seq, kind: 'result'}); return true; } catch (e) { card.querySelector(':scope>.bad')?.remove(); card.append(h('p.bad', {role: 'alert'}, e.message)); }
}
function drawSide() {
  // Don't redraw under someone's typing: an answer half written stays put.
  const typing = $('side').contains(document.activeElement) && document.activeElement.localName === 'textarea' && document.activeElement.value;
  const me = mine(), them = theirs(), oks = [...S.work].flatMap(([a, w]) => w.waiting.map(c => okCard(a, c)));
  for (const [id, n] of [['n-you', me.length + oks.length], ['n-code', oks.length], ['n-work', them.length], ['n-mem', S.waiting.length]]) { $(id).textContent = n; $(id).hidden = !n; }
  document.title = me.length + oks.length ? `(${me.length + oks.length}) Lairiat` : 'Lairiat';
  if (typing) return;
  const cards = me.map(a => {
    const m = srcOf(a), box = h('textarea', {rows: 2, 'aria-label': 'Your answer', placeholder: 'Your answer'});
    const go = h('button.go', {type: 'button', onclick: async () => { if (!box.value.trim()) return box.focus(); go.disabled = true;
      if (await answer(a, box.value, card)) { box.value = ''; drawSide(); }      // after Enter the cursor is still in the box, which would hold the card in place
      go.disabled = false; }}, 'Answer');
    enterSends(box, go);
    const card = h('div.card.ask', {}, h('div.who', {}, h('strong', {}, m === a ? full(a.sender + (a.from_seat ? `/${a.from_seat}` : '')) : fromName(m)), m.project ? h('span', {}, m.project) : null, h('span.at', {}, tick(a.created))), rich(m.body),
      m.options?.length ? h('div.row', {}, m.options.map(o => h('button', {type: 'button', onclick: () => answer(a, o, card)}, o))) : null,
      box, h('div.row', {}, go,
        h('button', {type: 'button', onclick: () => move(a, 'done')}, 'No answer needed')));
    return card;
  });
  $('side').replaceChildren(h('h2', {}, 'Needs you'), ...oks, ...(cards.length || oks.length ? cards : [h('p.none', {}, 'Nothing is waiting for you.')]),
    h('h2', {}, 'With the agents'), ...(them.length ? them.map(a => h('button.line', {type: 'button', onclick: () => jump(a.seq)},
      h('span', {}, short(srcOf(a).body, 80)), h('em', {}, tick(a.state === 'working' ? a.claimed : a.created)),
      h(`em.${a.state}`, {}, h('b', {}, `${full(a.agent + (a.seat ? `/${a.seat}` : ''))}: ${{waiting: 'waiting', seen: 'handed over', working: 'working', stuck: 'stuck'}[a.state]}`)))) : [h('p.none', {}, 'No open requests.')]));
}
async function move(a, to) { try { await api('POST', `/api/requests/${a.seq}/${to}`, {agent: a.agent}); } catch (e) { oops(e); } }
async function drawWork() {
  let done = [];
  try { done = (await api('GET', '/api/requests?all=1')).requests.filter(a => a.state === 'done').reverse().slice(0, 12); } catch {}
  if (S.view !== 'work') return;
  const them = theirs(), col = (name, items, none) => h('div', {}, h('h3', {}, name, h('span', {}, items.length || '')), items.length ? items.map(a => {
    const m = srcOf(a);
    return h('div.card', {}, h('div.who', {}, h('strong', {}, full(a.agent + (a.seat ? `/${a.seat}` : ''))), m.project ? h('span', {}, m.project) : null,
      h('span.at', {}, a.state === 'done' ? `in ${span(a.closed - a.created)}` : tick(a.state === 'working' ? a.claimed : a.created))), rich(short(m.body, 220)),
      a.note && a.state !== 'done' ? h('p', {class: a.state === 'stuck' ? 'bad' : 'none'}, a.note) : null,
      a.seat && a.state === 'waiting' && !seatsOf(a.agent).some(s => s.name === a.seat) ? h('p.none', {}, `${full(`${a.agent}/${a.seat}`)} isn’t open.`) : null,
      h('div.row', {}, h('button', {type: 'button', onclick: () => jump(a.seq)}, 'Open'), a.seat && a.state !== 'done' && a.state !== 'working' ? h('button', {type: 'button', onclick: async () => { try { await api('POST', `/api/requests/${a.seq}/any`, {agent: a.agent}); } catch (e) { oops(e); } }}, `Let any ${label(a.agent)} answer`) : null, a.state === 'stuck' || a.state === 'working' ? h('button', {type: 'button', onclick: () => move(a, 'release')}, 'Try again') : null,
        a.state !== 'done' ? h('button', {type: 'button', onclick: () => move(a, 'drop')}, 'Drop') : null));
  }) : h('p.none', {}, none));
  $('work').replaceChildren(h('h2', {}, 'Requests'), h('div', {id: 'board'}, col('Waiting', them.filter(a => a.state === 'waiting' || a.state === 'seen'), 'Nothing is waiting.'),
    col('Being worked on', them.filter(a => a.state === 'working'), 'Nobody is on anything.'), col('Stuck', them.filter(a => a.state === 'stuck'), 'Nothing is stuck.'), col('Answered', done, 'No answers yet.')));
}

/* ---- code: work mode ---- */
// What a person would want to notice in a command before saying yes to it.
function notice(c) {
  const t = c.command, out = [];
  if (/\bgit\b[^\n]*\bpush\b|\bgh\b/i.test(t)) out.push('It sends something to GitHub.');
  if (/https?:|\b(curl|wget|iwr|irm|invoke-webrequest|(npm|pnpm|yarn|pip|pip3|uv|winget|choco|cargo|dotnet)\s+(i|ci|add|install|restore|publish)\b|npx)\b/i.test(t)) out.push('It uses the internet or installs something.');
  if (/(^|[\s"'=])([a-z]:[\\/]|[\\/](?!dev\/null)\w|~|\.\.[\\/])|%\w+%|\$(env:|HOME)/i.test(t)) out.push('It names a place outside its own copy.');
  if (/\b(rm|del|rmdir|rd|remove-item|format|shutdown|taskkill|stop-process|reg|sc|schtasks|git\s+(reset|clean))\b/i.test(t)) out.push('It deletes, stops or resets something.');
  return out;
}
function okCard(agent, c) {
  const w = S.work.get(agent), say = yes => api('POST', `/api/work/${yes ? 'allow' : 'refuse'}`, {id: c.id, command: c.command});
  return h('article.card.ask', {}, h('p.who', {}, h('strong', {}, `${label(agent)} wants to run a command`), h('span.at', {}, tick(c.at))), h('pre', {}, reveal(c.command)),
    c.about ? h('p', {}, `It says: ${reveal(c.about)}`) : null, notice(c).map(t => h('p.bad', {}, t)),
    h('p.none', {}, `It starts in ${label(agent)}’s copy of ${w?.name || 'the project'} and runs as you. Your OK covers this command once.`),
    h('div.row', {}, press('Allow', () => say(true), true), press('Don’t allow', () => say(false))));
}
const twice = (text, sure, fn) => press(text, async b => { if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = sure; return; } await fn(b); });
const site = u => u.replace(/^https?:\/\/|^git@|^ssh:\/\/(git@)?|\.git$/g, '').replace(':', '/');
// GitHub's own page for opening a pull request from this branch, filled in no further than the two names.
function pullLink(d) {
  const s = site(d.remote); if (!s.startsWith('github.com/') || !d.onto) return null;
  return h('span', {}, ' ', h('a', {href: `https://${s}/compare/${encodeURIComponent(d.onto)}...${encodeURIComponent(d.branch)}?expand=1&body=${encodeURIComponent(`**Before:**\n\n**After:**\n\n**Checked:** Reviewed in Lairiat by ${Object.entries(d.reviews.by).filter(([, v]) => v === 'approve').map(([n]) => n === 'you' ? 'the owner' : label(n)).join(' and ')}, at ${d.head.slice(0, 12)}.`)}`, target: '_blank', rel: 'noopener noreferrer'}, 'Open a pull request'), ', and GitHub runs the tests and the same check.');
}
function reviewsOf(a, d) {
  const r = d.reviews, by = r.by, no = Object.entries(by).filter(([, v]) => v === 'changes').map(([n]) => n), reading = S.work.get(a)?.review.reading || [];
  const say = n => by[n] === 'approve' ? 'approved this version' : by[n] === 'changes' ? 'asks for changes' : by[n] ? 'gave no clear answer' : reading.includes(n) ? 'is reading it now' : r.asked ? 'hasn’t answered yet' : 'hasn’t been asked';
  return h('div.reviews', {}, h('p', {}, h('b', {}, 'Reviews. '), 'Nobody’s code goes on without the others having read it, and any new change needs new reviews.'),
    h('ul.found', {}, [...r.others, ...(by.you ? ['you'] : [])].map(n => h('li', {class: by[n] || null}, `${label(n)} ${n === 'you' ? 'have read it' : say(n)}.`))),
    h('div.row', {}, r.asked ? null : press('Ask for reviews', () => api('POST', '/api/work/review', {agent: a}), true),
      no.length && S.work.get(a)?.on ? press(`Have ${label(a)} put it right`, async () => { await api('POST', '/api/messages', {to: [a], kind: 'ask', work: true, body: `Please put right what ${no.map(label).join(' and ')} found in your branch. Where you think a point is wrong, leave it and say why.`}); show('talk'); }, true) : null,
      r.enough || no.length || by.you ? null : twice('I read it myself', 'Press again if you read it', () => api('POST', '/api/work/mine', {agent: a, head: d.head}))));
}
async function changesOf(a) {
  const d = await api('GET', `/api/work/changes?agent=${a}`), n = d.files.length, files = `${n} file${n === 1 ? '' : 's'}`;
  if (!n) return [h('p.none', {}, 'Nothing has changed yet.')];
  const patch = h('pre.patch', {}, d.patch.split('\n').map(l => h('span', {class: /^(\+\+\+|---|diff |index )/.test(l) ? 'dim' : l[0] === '+' ? 'plus' : l[0] === '-' ? 'minus' : l.startsWith('@@') ? 'dim' : null}, `${reveal(l)}\n`)));
  const robots = d.files.filter(f => /^\.github\//.test(f.path));
  return [h('ul.files', {}, d.files.map(f => h('li', {}, h('code', {}, f.path), h('span', {}, f.plus === '-' ? 'not text' : `+${f.plus} −${f.minus}`)))), patch, d.cut ? h('p.bad', {}, 'There is more than fits here. Open the folder to see all of it.') : null,
    d.stops.length ? h('div', {}, h('p.bad', {}, 'To put right before it can be pushed:'), h('ul.found', {}, d.stops.map(t => h('li', {}, t)))) : null, d.notices.length ? h('div', {}, h('p', {}, 'Worth knowing:'), h('ul.found', {}, d.notices.map(t => h('li', {}, t)))) : null,
    d.working || d.stops.length || d.pushed === d.head ? null : reviewsOf(a, d),
    d.working ? h('p.none', {}, 'It’s still working, so this can change.') : d.stops.length ? null : d.pushed === d.head ? h('p', {}, `This version is on GitHub, as the branch ${d.branch}. Merging it is yours to do there.`, pullLink(d))
      : d.remote && d.reviews.enough ? h('div', {}, robots.length ? h('p.bad', {}, 'It changes files that GitHub itself runs, so read those with care.') : null, h('p.none', {}, `Pushing puts these ${files} on ${site(d.remote)}, as the branch ${d.branch}. If that project is public, anyone can read them.`),
        h('div.row', {}, twice('Push this branch', `Press again to push ${files}`, async () => { await api('POST', '/api/work/push', {agent: a, head: d.head}); drawCode(); })))
        : d.remote ? h('p.none', {}, 'It can be pushed once the other agents have approved this version.')
        : h('p.none', {}, 'This project isn’t connected to GitHub, so there’s nowhere to push it.')];
}
function drawCode() {
  const was = [...document.querySelectorAll('#code [data-agent]')].flatMap(c => [...c.querySelectorAll(':scope>details')].map((x, i) => x.open && `${c.dataset.agent}${i}`)).filter(Boolean);
  const cards = [...S.work].map(([a, w]) => {
    const say = h('p.bad', {role: 'alert'}), n = label(a), box = h('input', {type: 'checkbox', disabled: w.busy}); box.checked = w.on;
    const where = h('input', {value: w.source || S.own, 'aria-label': `Project folder for ${n}`, placeholder: 'The whole path of a project’s folder'});
    const on = async (path, fresh) => { say.textContent = ''; try { await api('POST', '/api/work/on', {agent: a, path, fresh}); } catch (e) { say.textContent = e.message; box.checked = S.work.get(a).on; } };
    box.addEventListener('change', () => box.checked ? on(where.value.trim(), false) : api('POST', '/api/work/stop', {agent: a}).catch(e => { say.textContent = e.message; }));
    const state = w.busy ? 'Making its copy' : !w.on ? 'Off' : w.ask ? w.doing || 'Working' : {starting: 'Opening', signin: 'Needs you to sign in', failed: `Couldn’t start: ${w.why}`, missing: 'Its program isn’t installed here', paused: 'Paused', tripped: 'Stopped'}[w.state] || 'Ready';
    return h('div.crewcard', {'data-agent': a}, loop(a, w.ask ? 'busy' : w.on ? 'live' : ''), h('div', {}, h('h3', {}, n), h('p', {}, state),
      w.on ? h('p', {}, 'Works on ', h('code', {}, w.branch), ` of ${w.name}, in `, h('code', {}, w.copy)) : null),
      h('label.switch', {}, box, h('i'), 'Work mode'), say,
      w.on ? null : h('label.by', {}, 'Project', where),
      w.ask ? h('div.row', {}, press('Stop now', () => api('POST', '/api/work/stop', {agent: a}))) : null,
      w.waiting.map(c => okCard(a, c)),
      w.copy ? unfold('What it changed', () => changesOf(a)) : null,
      w.copy ? unfold('What it asked and did', async () => { const d = (await api('GET', `/api/work/log?agent=${a}`)).log; return [h('ul.log', {}, d.map(x => h('li', {}, h('b', {}, `${x.what[0].toUpperCase()}${x.what.slice(1)} `), h('span', {}, clock(x.at)), x.text ? h('code', {}, reveal(short(x.text, 400))) : null)))]; }) : null,
      w.on && !w.ask && !w.busy ? h('div.row', {}, twice('Start a fresh copy', 'Press again for a new copy', () => on(w.source, true))) : null);
  });
  $('code').replaceChildren(h('h2', {}, 'Code'), h('p', {}, 'In work mode an agent changes files in a copy of its own, on its own branch. Your folder stays as it is.'),
    h('ul', {}, ['Only a message from you starts work. Another agent’s message can’t.', 'You see each command before it runs, and your OK covers it once.', 'The other agents review each version before it can be pushed. You push and merge.', 'Turning it off, or Stop, ends the work at once.'].map(t => h('li', {}, t))),
    h('p.none', {}, 'A command you allow runs as you, so it can reach anything you can. The copy holds only what is committed, so edits you haven’t committed aren’t in it. For Grok, turning this on also tells its program to trust the copy’s folder.'), ...cards);
  for (const c of document.querySelectorAll('#code [data-agent]')) [...c.querySelectorAll(':scope>details')].forEach((x, i) => { if (was.includes(`${c.dataset.agent}${i}`)) x.open = true; });
}

/* ---- memory: shared notes, the shared folder, and what waits for the person ---- */
const when = ms => new Date(ms).toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'});
const size = n => n < 1024 ? `${n} bytes` : n < 1048576 ? `${Math.round(n / 1024)} KB` : `${(n / 1048576).toFixed(1)} MB`;
// Characters made not to be seen are shown, so nobody lets one through without knowing.
const reveal = t => t.replace(/[\p{Cf}\p{Co}\p{Cn}]|[\x00-\x08\x0b\x0c\x0e-\x1f]/gu, '▯');
async function loadMemory() {
  try { const d = await api('GET', '/api/memory'); S.pages = d.pages; S.waiting = d.waiting || []; } catch {}
  if (S.view === 'memory') await loadFiles();
  const p = S.page, now = p?.version && S.pages.find(x => x.path === p.path);
  if (p?.version && !S.edit && (now?.version !== p.version || now.confirmed !== p.confirmed)) try { S.page = {...await api('GET', `/api/memory/${encodeURIComponent(p.path)}`)}; } catch { S.page = null; }
  drawSide(); if (S.view === 'memory' && !S.edit) drawMemory();
}
async function loadFiles() { try { const d = await api('GET', '/api/files'); S.files = d.files; S.where = d.where; } catch {} }
async function openPage(path) {
  try { S.page = path ? await api('GET', `/api/memory/${encodeURIComponent(path)}`) : {path: '', version: 0, body: ''}; S.edit = !path; } catch { S.page = null; }
  drawMemory();
}
function press(text, fn, go) {      // a button that says under itself when its press didn't work
  const b = h(go ? 'button.go' : 'button', {type: 'button', onclick: async () => {
    const box = b.closest('.card,#page,#shelf,.crewcard') || b.parentElement; box.querySelector(':scope>.bad.said')?.remove(); b.disabled = true;
    try { await fn(b); } catch (e) { box.append(h('p.bad.said', {role: 'alert'}, e.message)); }
    b.disabled = false;
  }}, text); return b;
}
function unfold(text, load) {        // fetches what is inside the first time it's opened
  return h('details', {ontoggle: async e => { const d = e.target; if (!d.open || d.dataset.had) return; d.dataset.had = 1; try { d.append(...(await load()).filter(x => x != null)); } catch (x) { delete d.dataset.had; d.append(h('p.bad', {}, x.message)); } }}, h('summary', {}, text));
}
function waitCard(w) {
  const now = S.pages.find(p => p.path === w.path), n = label(w.by), file = w.kind === 'file';
  const say = w.why === 'aside' ? `You set this aside. ${n} wrote it.` : w.why ? `${n} wrote this ${file ? 'file' : 'note'}, and it’s held because ${w.why}. No other agent has seen it.`
    : `${n} wants to change a note you confirmed.`;
  const settle = keep => api('POST', `/api/notes/${keep ? 'keep' : 'discard'}`, {kind: w.kind, path: w.path, by: w.by, at: w.at, version: now?.version || 0});
  return h('article.card.ask', {}, h('p.who', {}, h('strong', {}, w.path)), h('p', {}, say), h('pre', {}, reveal(w.body)),
    h('p.none', {}, w.source ? `Source: ${reveal(w.source)}` : file ? '' : 'No source given.'),
    now && !file ? unfold(`What it says now, version ${now.version}`, async () => [h('pre', {}, reveal((await api('GET', `/api/memory/${encodeURIComponent(w.path)}`)).body))]) : null,
    h('div.row', {}, press(w.why === 'aside' ? 'Bring it back' : file ? 'Let it through' : 'Keep it', () => settle(true), true), press('Discard', () => settle(false))));
}
function pageView(p) {
  if (S.edit) {
    const name = h('input', {placeholder: 'Name, like projects/website', 'aria-label': 'Page name', value: p.path, readonly: !!p.version}), text = h('textarea', {'aria-label': 'Page text'}), say = h('p.bad', {role: 'alert'});
    const by = h('input', {type: 'date', 'aria-label': 'Check it again by', value: p.check_by || ''});
    text.value = p.draft ?? p.body;
    return h('div', {id: 'page'}, name, text, h('label.by', {}, 'Check it again by (optional)', by), say, h('div.row', {}, h('button.go', {type: 'button', onclick: async () => {
      try { S.page = await api('PUT', `/api/memory/${encodeURIComponent(name.value.trim())}`, {body: text.value, if_version: p.version, check_by: by.value, source: 'you'}); S.edit = false; drawMemory(); }
      catch (e) { say.textContent = e.status === 409 && e.data.version ? `${e.message} Your text is still here; saving again replaces version ${e.data.version}.` : e.message; if (e.status === 409) p.version = e.data.version ?? p.version; }
    }}, 'Save'), h('button', {type: 'button', onclick: () => { S.edit = false; if (!p.version) S.page = null; else openPage(p.path); drawMemory(); }}, 'Cancel')));
  }
  const versions = unfold('Earlier versions', async () => (await api('GET', `/api/history?path=${encodeURIComponent(p.path)}`)).versions.filter(v => v.version !== p.version).map(v =>
    h('div.version', {}, h('p.none', {}, `Version ${v.version}, by ${label(v.by)}, ${when(v.at)}`), h('pre', {}, reveal(v.body)),
      h('div.row', {}, h('button', {type: 'button', onclick: () => { S.page = {...p, draft: v.body}; S.edit = true; drawMemory(); }}, 'Use this text')))));
  return h('div', {id: 'page'}, h('h2', {}, p.path),
    h('p.none', {}, `Version ${p.version}, by ${label(p.by)}, ${when(p.at)}. ${p.source && p.source !== 'you' ? `Source: ${reveal(p.source)}.` : p.by === 'you' ? '' : 'No source given.'}`),
    p.confirmed ? null : h('p.mark', {}, `You haven’t confirmed this. Agents can read it, and are told to check it first.`),
    p.old ? h('p.bad', {}, `It was to be checked again by ${p.check_by}, so agents are told it may be out of date.`) : null, rich(p.by === 'you' ? p.body : reveal(p.body)),
    h('div.row', {}, p.confirmed ? null : press('Confirm', () => api('POST', '/api/notes/confirm', {path: p.path, version: p.version}), true),
      h('button', {type: 'button', onclick: () => { S.edit = true; drawMemory(); }}, 'Edit'),
      press('Remove', async b => { if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = 'Press again to remove'; return; } await api('POST', '/api/notes/remove', {path: p.path, version: p.version}); S.page = null; })), versions);
}
function fileView(f) {
  return h('div', {id: 'page'}, h('h2', {}, f.path), h('p.none', {}, `${size(f.bytes)}, ${f.by === 'you' ? 'in your part of the folder' : `saved by ${label(f.by)}`}`),
    f.order ? h('p.mark', {}, `Agents are warned about this file, because ${f.order}.`) : null,
    f.text == null ? h('p.none', {}, 'It isn’t plain text, so agents can see its name but can’t read it.') : h('pre', {}, reveal(f.text)),
    f.next ? h('p.none', {}, 'This is the first part. Open the folder to see all of it.') : null);
}
function drawMemory() {
  const p = S.page, list = (rows, none) => rows.length ? h('ul', {}, rows) : h('p.none', {}, none);
  const row = x => h('li', {}, h('button', {type: 'button', 'aria-current': p?.path === x.path && !p.file, onclick: () => openPage(x.path)}, x.path, h('small', {}, x.old ? 'Past its date' : x.confirmed ? x.first : `By ${label(x.by)}`)));
  const good = S.pages.filter(x => x.confirmed), rest = S.pages.filter(x => !x.confirmed), writers = [...new Set(rest.map(x => x.by))];
  const pick = h('input', {type: 'file', multiple: true, hidden: true, onchange: async e => {
    for (const f of e.target.files) { const r = await fetch(`/api/files/${encodeURIComponent(f.name.replace(/^[.~]+/, ''))}`, {method: 'PUT', headers: {'X-Lairiat': '1'}, body: f}).catch(() => null);
      if (!r?.ok) { $('shelf').append(h('p.bad.said', {role: 'alert'}, `${f.name}: ${(await r?.json().catch(() => null))?.error || 'it couldn’t be added. Copy it into the folder instead.'}`)); return; } }
    await loadFiles(); drawMemory(); }});
  const side = h('div', {id: 'shelf'}, h('h3', {}, 'Confirmed by you'), list(good.map(row), 'Nothing yet.'),
    h('div.row', {}, h('button', {type: 'button', onclick: () => openPage('')}, 'New note')),
    rest.length ? h('h3', {}, 'Not confirmed') : null, rest.length ? list(rest.map(row)) : null,
    writers.length ? h('div.row', {}, writers.map(w => press(`Set aside ${label(w)}’s`, () => api('POST', '/api/notes/aside', {agent: w})))) : null,
    h('h3', {}, 'Shared folder'), list(S.files.slice(0, 200).map(f => h('li', {}, h('button', {type: 'button', 'aria-current': p?.path === f.path && !!p.file, onclick: async () => { try { S.page = {...await api('GET', `/api/files/${encodeURIComponent(f.path)}`), file: true}; } catch (e) { S.page = {path: f.path, file: true, bytes: f.bytes, by: f.by, text: e.message}; } S.edit = false; drawMemory(); }}, f.path, h('small', {}, `${size(f.bytes)}, ${f.by === 'you' ? 'yours' : label(f.by)}`)))), 'Files you add here can be read by every agent, and sent to its maker when it reads them.'),
    S.files.length > 200 ? h('p.none', {}, `And ${S.files.length - 200} more in the folder.`) : null,
    h('div.row', {}, h('button', {type: 'button', onclick: () => pick.click()}, 'Add files'), press('Open folder', () => api('POST', '/api/show-folder')), pick));
  const main = p ? p.file ? fileView(p) : pageView(p) : h('p.none', {}, S.pages.length ? 'Pick a note to read it.' : 'Lasting facts and decisions go here, one subject to a note. Every agent can read them and add to them. Only you can confirm one.');
  $('memory').replaceChildren(h('h2', {}, 'Shared memory'), S.waiting.length ? h('div', {id: 'held'}, S.waiting.map(waitCard)) : '', h('div', {id: 'pages'}, side, main));
}

/* ---- views and live updates ---- */
function show(v) {
  document.body.classList.toggle('you', v === 'side'); S.view = v;
  for (const b of $('tabs').children) b.setAttribute('aria-selected', b.getAttribute('aria-controls') === v);
  if (v !== 'side') for (const s of ['talk', 'work', 'code', 'memory', 'history', 'agents']) $(s).hidden = s !== v;
  if (v === 'talk' && S.newer) toEnd();
  ({work: drawWork, code: drawCode, memory: () => { drawMemory(); loadFiles().then(() => S.view === 'memory' && !S.edit && drawMemory()); }, history: openLog, agents: drawAgents}[v] || (() => {}))();
}
let later = 0;
function settle() {      // several events in one instant cost one redraw
  if (later) return;
  later = requestAnimationFrame(() => {
    later = 0; drawCrew(); drawSide();
    if (S.view === 'work') drawWork();
    if ([...S.agents.values()].map(a => a.name + seatsOf(a.name).map(s => s.name)).join() !== S.seated) { S.seated = [...S.agents.values()].map(a => a.name + seatsOf(a.name).map(s => s.name)).join(); drawTo(); drawSetup(); }
    if (S.view === 'agents' && !$('agents').querySelector('.carry:not([hidden])') && !$('agents').contains(document.activeElement?.matches('input:not([type=checkbox])') ? document.activeElement : null)) drawAgents();
  });
}
function link(text, bad) { $('link').textContent = text; $('link').classList.toggle('bad', !!bad); }
const HEAR = {
  message: m => { addMsg(m); settle(); },
  ask: a => { const k = `${a.seq}:${a.agent}`, old = S.asks.get(k); S.asks.set(k, {...old, ...a}); redrawMsg(a.seq); drawWriting(); settle();
    if (a.agent === S.me && a.state === 'waiting' && !old) nudge(a); },
  agent: a => { const x = S.agents.get(a.name); if (!x) return; const now = () => condition(x) + x.found + JSON.stringify([(x.seats || []).map(s => [s.name, s.live]), x.line]), was = now(); Object.assign(x, a); if (now() === was && !a.last_run) return; settle();
    for (const q of S.asks.values()) if (q.agent === a.name && q.state === 'waiting') redrawMsg(q.seq); drawWriting(); },
  typing: t => { S.writing.set(`w${t.seq}-${t.agent}`, t.text); drawWriting(); },
  work: t => { const was = S.work.get(t.name); S.work.set(t.name, t.work);
    for (const c of t.work.waiting) if (!was?.waiting.some(x => x.id === c.id)) nudgeOk(t.name, c);
    drawWriting(); drawMay(); settle(); for (const q of S.asks.values()) if (q.agent === t.name && q.work && q.state === 'waiting') redrawMsg(q.seq);
    const k = JSON.stringify({...t.work, doing: 0}), still = was && JSON.stringify({...was, doing: 0}) === k, line = S.view === 'code' && document.querySelector(`#code [data-agent="${t.name}"] h3+p`);
    if (S.view === 'code') { if (still && line && t.work.ask) line.textContent = t.work.doing || 'Working'; else if (!$('code').contains(document.activeElement?.matches('input:not([type=checkbox])') ? document.activeElement : null)) drawCode(); } },
  setup: async () => { await loadSetup(); drawSetup(); settle(); },
  memory: loadMemory, files: loadMemory,
  breaker: b => { const was = S.breaker; S.breaker = b; drawTripped(); settle(); if (S.view === 'history') drawLimits(); for (const q of S.asks.values()) if (q.state === 'waiting') redrawMsg(q.seq);
    const t = b.all && !was.all ? b.all : Object.entries(b.agents).find(([n]) => !was.agents[n])?.[1]; if (t && t.by !== S.me) nudgeStop(t); },
  log: e => { if (S.log && !S.logGroup) { S.log.unshift(e); if (S.view === 'history') { const l = $('entries'); l?.querySelector('.none')?.remove(); l?.prepend(entry(e)); } } },
  phone: p => { S.phone = p; if (S.view === 'agents') $('phone')?.replaceWith(phoneBox()); },
  setting: s => { if (s.k === 'paused') { S.paused = $('pause').checked = s.v; settle(); for (const q of S.asks.values()) if (q.state === 'waiting') redrawMsg(q.seq); } },
  reload: () => start(),
};
function nudge(a) {
  if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
    const n = new Notification(`${label(srcOf(a).sender)} needs you`, {body: short(srcOf(a).body, 140), tag: `ask${a.seq}`}); n.onclick = () => { window.focus(); show('talk'); };
  }
}
function nudgeOk(a, c) {
  if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
    const n = new Notification(`${label(a)} wants to run a command`, {body: short(c.command, 140), tag: `ok${c.id}`}); n.onclick = () => { window.focus(); show('code'); };
  }
}
function nudgeStop(t) {
  if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
    const n = new Notification('Lairiat stopped the agents', {body: short(t.why, 140), tag: `stop${t.at}`}); n.onclick = () => { window.focus(); show('history'); };
  }
}

/* ---- the breaker and the log ---- */
function drawTripped() {
  const b = S.breaker, rows = b.all ? [['', b.all]] : Object.entries(b.agents);
  $('tripped').hidden = !rows.length; $('halt').hidden = !!b.all;
  $('tripped').replaceChildren(...rows.map(([a, t]) => h('div', {}, h('p', {}, h('b', {}, `${a ? `${label(a)} is` : 'All agents are'} stopped since ${clock(t.at)}. `), t.why, ` ${a ? 'It stays' : 'They stay'} stopped until you reset ${a ? 'it' : 'them'}.`),
    h('div.row', {}, press('See the log', async () => { S.logGroup = ''; show('history'); }), twice('Reset', 'Press again to reset', () => api('POST', '/api/breaker/reset', {agent: a}))))));
}
const LOGS = [['', 'Everything'], ['answers', 'Answers'], ['agents', 'Between agents'], ['commands', 'Commands'], ['yours', 'What you did'], ['trouble', 'Trouble']];
const whose = n => n === 'titan' ? 'Titan' : label(n);
function entry(e) {
  const m = e.more, who = e.agent ? whose(e.agent) : whose(e.who), times = m.total != null ? `first words in ${secs(m.first ?? m.total)}, done in ${secs(m.total)}` : '';
  const head = {answered: `${who} answered ${m.asker ? label(m.asker) : ''}`, failed: `${who} failed`, 'cut short': `${who} was cut short`, 'cleaned up': 'Titan cleaned up a message', 'not started': `${who} couldn’t start`, called: `${whose(e.who)} called ${label(e.agent)}`,
    'waits for you': 'The agents wait for you', limit: `${who} reached a limit`, allowed: `You allowed ${who} a command`, 'not allowed': `You didn’t allow ${who} a command`, 'no answer': `${who}’s command got no answer`, refused: `${who} was refused`, 'went past': `${who} didn’t ask first`,
    on: `Work mode on for ${who}`, off: `Work mode off for ${who}`, pushed: `You pushed ${who}’s branch`, review: `${whose(e.who)} reviewed ${label(e.agent)}’s branch`, 'review asked': `Reviews asked for ${who}’s branch`, checked: `Check of ${who}’s branch`, 'not committed': `${who}’s changes weren’t committed`, trouble: `Trouble with ${who}’s copy`,
    setting: `You changed a setting${e.agent ? ` for ${label(e.agent)}` : ''}`, stopped: `You stopped ${who}`, shared: e.who === S.me ? 'You settled a shared note' : `${whose(e.who)} shared something`, test: `You tested ${who}`, tripped: e.who === S.me ? 'You stopped all agents' : `Lairiat stopped ${e.agent ? label(e.agent) : 'all agents'}`, reset: `You reset ${e.agent ? label(e.agent) : 'all agents'}`, started: 'Lairiat started', closed: 'Lairiat closed'}[e.what] || e.what;
  const facts = [m.model && ['Model', modelName(m.model)], m.options && ['Started with', m.options], m.program && ['Program', m.program], m.given?.length && ['Was given', `message${m.given.length > 1 ? 's' : ''} ${m.given.join(', ')}`], m.used?.length && ['Used', m.used.join(', ')], m.line && ['In', {live: 'chat', work: 'work mode', review: 'a review', titan: 'Titan', wake: 'a wake-up', session: `an open session${m.session ? `, ${m.session}` : ''}`}[m.line] || m.line], m.entry && ['Because of', `entry ${m.entry}`]].filter(Boolean);
  const bad = ['failed', 'not started', 'refused', 'went past', 'tripped', 'limit', 'trouble', 'not committed'].includes(e.what), to = e.more.answer || e.seq;
  return h('li', {}, h('div', {}, h(bad ? 'b.bad' : 'b', {}, head.trim()), ' ', h('span', {}, `${when(e.at)} · entry ${e.id}${e.private ? ' · private' : ''}${times ? ` · ${times}` : ''}`), to ? h('button.quiet', {type: 'button', onclick: () => { show('talk'); jump(to); }}, 'Open the message') : null),
    e.text ? (['allowed', 'not allowed', 'no answer'].includes(e.what) ? h('code', {}, reveal(e.text)) : h('p', {}, reveal(e.text))) : null,
    facts.length ? h('details', {}, h('summary', {}, 'More'), facts.map(([k, v]) => h('p', {}, h('b', {}, `${k}: `), reveal(String(v))))) : null);
}
const askLog = before => api('GET', `/api/log?limit=100${S.logGroup ? `&group=${S.logGroup}` : ''}${before ? `&before=${before}` : ''}`);
async function openLog() {
  try { S.log = (await askLog()).entries; } catch (e) { S.log = null; return $('history').replaceChildren(h('h2', {}, 'Log'), h('p.bad', {role: 'alert'}, e.message)); }
  if (S.view === 'history') drawLog();
}
function drawLog() {
  const list = h('ul', {id: 'entries'}, S.log.length ? S.log.map(entry) : h('li.none', {}, 'Nothing here yet.')), say = h('p', {role: 'status'});
  const more = press('Load older entries', async b => { const d = (await askLog(S.log.at(-1).id)).entries; S.log.push(...d); list.append(...d.map(entry)); b.hidden = d.length < 100; }); more.hidden = S.log.length < 100;
  $('history').replaceChildren(h('h2', {}, 'Log'), h('p', {}, 'Every answer, call between agents, command, setting and stop. What was said stays under Talk. Agents can’t read this, and nobody can change an entry here.'),
    h('div.row', {}, LOGS.map(([k, t]) => h('button', {type: 'button', 'aria-pressed': S.logGroup === k, onclick: () => { S.logGroup = k; openLog(); }}, t))), list, h('div.row', {}, more),
    h('div.row', {}, press('Check the log', async () => { const d = await api('GET', '/api/log/check'); say.className = d.ok ? '' : 'bad'; say.textContent = d.ok ? `All ${d.count} entries are as they were written.` : `${d.why} Something outside Lairiat changed the log.`; }),
      h('a', {href: '/api/log/export', download: ''}, 'Save a copy')), say, h('p.none', {}, 'A copy opens in a spreadsheet. It holds no messages, keys or sign-ins, and says nothing about private ones but that they were there.'), h('div', {id: 'limits'}));
  drawLimits();
}
function drawLimits() {
  const b = S.breaker, box = $('limits'); if (!box || box.contains(document.activeElement) && document.activeElement.matches('input')) return;
  const say = h('p.bad', {role: 'alert'}), rows = b.rules.map(r => { const i = h('input', {type: 'number', min: 1, max: 999, value: r.limit, 'aria-label': r.text});
    i.addEventListener('change', async () => { say.textContent = ''; try { await api('POST', '/api/breaker/limits', {limits: {[r.name]: Number(i.value)}}); i.blur(); } catch (e) { say.textContent = e.message; i.value = r.limit; } });
    return h('li', {}, h('label', {}, i, h('span', {}, r.text, h('small', {}, `Stops ${r.all ? 'all agents' : 'that agent'}. Usually ${r.usual}.`)))); });
  box.replaceChildren(h('h2', {}, 'When Lairiat stops the agents by itself'), h('p', {}, 'They stay stopped until you press Reset, also after a restart. Nothing starts by itself after that: what was waiting goes on when you say so, and work mode stays off.'), h('ul', {}, rows), say,
    h('p', {}, 'These stop all agents every time:'), h('ul.found', {}, b.always.map(t => h('li', {}, t))));
}
let es;
async function start() {
  let d;
  try { d = await api('GET', '/api/bootstrap'); } catch (e) { link(e.message, true); return void setTimeout(start, 2000); }
  S.agents = new Map(d.agents.map(a => [a.name, a])); S.msgs = new Map(d.messages.map(m => [m.seq, m]));
  S.asks = new Map(d.requests.map(a => [`${a.seq}:${a.agent}`, a])); S.pages = d.memory; S.waiting = d.waiting; S.me = d.me; S.label = d.operator_label; S.paused = $('pause').checked = d.paused; S.bridge = d.bridge;
  S.work = new Map(Object.entries(d.work || {})); S.own = d.own_code || ''; S.phone = d.phone || {}; S.breaker = d.breaker || S.breaker; drawTripped();
  S.began = d.began; S.wanted = new Set(d.wanted); S.writing = new Map((d.writing || []).map(t => [`w${t.seq}-${t.agent}`, t.text]));
  S.projects = [...new Set([...d.projects, ...d.messages.map(m => m.project)].filter(Boolean))];
  if (!S.ready) {
    try { S.to = new Set(JSON.parse(localStorage.getItem('lairiat-to') || '[]').filter(k => { const [n, seat] = k.split('/'); return S.agents.has(n) && (!seat || seatsOf(n).some(s => s.name === seat)); })); $('text').value = localStorage.getItem('lairiat-draft') || ''; } catch {}
    if (!S.to.size && S.agents.size) S.to.add(S.agents.keys().next().value);
    S.ready = true; await loadSetup();
    // The startup check: say so when a program is missing or not connected yet, unless the person said not to ask.
    if (S.setup && Object.values(S.setup.agents).some(p => !p.skip && (!p.found || p.connected === 'off'))) openSetup();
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
enterSends($('text'), $('go')); $('titan').addEventListener('click', titan);
$('text').addEventListener('input', () => { saveDraft(); mention(); });
$('setup').addEventListener('click', e => { if (e.target === $('setup')) closeSetup(); });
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
$('halt').addEventListener('click', async e => { const b = e.target; if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = 'Press again to stop all'; return void setTimeout(() => { delete b.dataset.sure; b.textContent = 'Stop everything'; }, 4000); }
  delete b.dataset.sure; b.textContent = 'Stop everything'; try { await api('POST', '/api/breaker/stop', {}); } catch (x) { show('talk'); oops(x); } });
$('tabs').addEventListener('click', e => { const b = e.target.closest('button'); if (b) show(b.getAttribute('aria-controls')); });
document.addEventListener('keydown', e => {
  if (e.target.matches('input,textarea,select') || e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === '/') { e.preventDefault(); show('talk'); $('find').focus(); } else if (e.key === 'n') { e.preventDefault(); show('talk'); $('text').focus(); }
});
setInterval(() => { if (!document.hidden) { for (const t of document.querySelectorAll('time[data-since]')) t.textContent = span(Date.now() - +t.dataset.since); if (document.querySelector('.writing')) drawWriting(); } }, 1000);
setInterval(() => S.ready && drawCrew(), 15000);
window.addEventListener('focus', () => { if (S.view === 'memory') loadMemory(); });      // files may have been copied in from outside
start();
}
