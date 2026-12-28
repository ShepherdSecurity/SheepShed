'use strict';
// The whole SheepShed screen. The server sends JSON (app/shelf.py); everything here is drawn with text nodes, never HTML from data.
const $ = id => document.getElementById(id);
const LEVELS = [['full', 'Full'], ['half', 'Half'], ['order', 'Order']];
const S = {sections: [], locations: [], products: [], tab: 'shelf', level: '', place: 0, section: 0};

function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === false || v == null) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else if (k in e && k !== 'list') e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...kids.flat().filter(x => x != null && x !== false));
  return e;
}
const pressed = on => on ? 'true' : 'false';

async function api(method, path, body) {
  const raw = body instanceof Blob;
  let r;
  try {
    r = await fetch(path, {method, headers: {'X-SS': '1', ...(raw ? {'Content-Type': 'application/octet-stream'} : body ? {'Content-Type': 'application/json'} : {})},
      body: raw ? body : body && JSON.stringify(body)});
  } catch (e) { throw new Error("No connection. That wasn't saved."); }
  if (r.status === 401) { location.href = '/auth/login'; throw new Error('Sign in again.'); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : "That didn't save. Check it and try again.");
  return j;
}

let toastTimer;
const hideToast = () => { if ($('toast').matches(':popover-open')) $('toast').hidePopover(); };
function toast(text, label, action) {
  clearTimeout(toastTimer);
  $('toast').replaceChildren(el('span', {}, text), label ? el('button', {onclick: () => { hideToast(); action(); }}, label) : '');
  hideToast();
  $('toast').showPopover();   // a popover, so it shows on top of an open sheet too
  toastTimer = setTimeout(hideToast, label ? 7000 : 4000);
}

// ---------- sheets: the phone's Back button closes them ----------
function openSheet(dialog) { if (!dialog.open) { dialog.showModal(); history.pushState({sheet: dialog.id}, ''); } }
function closeSheet() { history.back(); }
addEventListener('popstate', () => { for (const d of [$('viewer'), $('sheet')]) if (d.open) { d.close(); d.replaceChildren(); return; } });
for (const d of [$('sheet'), $('viewer')]) d.addEventListener('cancel', e => { e.preventDefault(); closeSheet(); });
const sheetHead = title => el('div', {class: 'sheethead'}, el('h2', {}, title), el('button', {class: 'close', 'aria-label': 'Close', onclick: closeSheet}, '✕'));

// ---------- data ----------
const product = id => S.products.find(p => p.id === id);
function keep(p) {
  const i = S.products.findIndex(x => x.id === p.id);
  if (i < 0) S.products.push(p); else S.products[i] = p;
  S.products.sort((a, b) => a.name.localeCompare(b.name, undefined, {sensitivity: 'base', numeric: true}));
}
const saving = new Map();   // one save at a time per product, so quick taps land in the order they were made
function change(id, values) {
  Object.assign(product(id), values);
  draw();
  const job = (saving.get(id) || Promise.resolve()).then(() => api('PATCH', '/api/products/' + id, values));
  saving.set(id, job.catch(() => {}));
  return job.catch(async e => { toast(e.message); await load().catch(() => {}); });
}
async function load() {
  Object.assign(S, await api('GET', '/api/shelf'));
  draw();
}

// ---------- drawing ----------
const noPhoto = () => { const t = document.createElement('template'); t.innerHTML = '<svg viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linejoin="round" aria-hidden="true"><path d="M6 15h9l3-5h12l3 5h9v24H6z"/><circle cx="24" cy="26" r="7"/></svg>'; return t.content.firstChild; };
function picture(p) {
  const has = p.photos.length;
  return el('button', {class: 'pic', 'aria-label': has ? `Photo of ${p.name}` : `Add a photo of ${p.name}`, onclick: () => has ? viewer(p) : productSheet(p)},
    has ? el('img', {src: `/photos/${p.photos[0]}/thumb`, alt: '', loading: 'lazy'}) : noPhoto());
}
function words(p, extra) {
  return el('button', {class: 'words', 'aria-label': `Edit ${p.name}`, onclick: () => productSheet(p)},
    el('b', {}, p.name), p.detail && el('small', {}, p.detail), extra && el('small', {}, extra));
}
const placesUsed = () => new Set(S.products.map(p => p.location_id)).size > 1;
const placeName = id => (S.locations.find(l => l.id === id) || {}).name;

function shelfRow(p) {
  return el('article', {class: 'row', 'data-id': p.id}, picture(p), words(p, placesUsed() && placeName(p.location_id)),
    el('div', {class: 'levels', role: 'group', 'aria-label': `How much ${p.name}`}, LEVELS.map(([k, label]) =>
      el('button', {'data-level': k, 'aria-pressed': pressed(p.level === k), onclick: () => { if (product(p.id).level !== k) change(p.id, {level: k}); }}, label))));
}
function matches(p) {
  const text = [p.name, p.detail, p.brand, p.part_number, p.buy_from, p.notes].join(' ').toLowerCase();
  return (!S.level || p.level === S.level) && (!S.place || p.location_id === S.place)
    && $('search').value.toLowerCase().split(/\s+/).every(w => text.includes(w));
}
function drawShelf() {
  const chip = (label, on, click) => el('button', {'aria-pressed': pressed(on), onclick: () => { click(); draw(); }}, label);
  if (!placesUsed()) S.place = 0;
  $('chips').replaceChildren(...[['', 'All'], ['half', 'Half'], ['order', 'Order']].map(([k, label]) => chip(label, S.level === k, () => { S.level = k; })),
    ...(placesUsed() ? S.locations.map(l => chip(l.name, S.place === l.id, () => { S.place = S.place === l.id ? 0 : l.id; })) : []));
  const shown = S.products.filter(matches);
  $('sections').replaceChildren(...S.sections.map(s => [s, shown.filter(p => p.section_id === s.id)]).filter(([, ps]) => ps.length)
    .map(([s, ps]) => el('section', {}, el('h2', {}, s.name), el('div', {class: 'rows'}, ps.map(shelfRow)))));
  $('no-match').hidden = shown.length > 0;
}

const money = c => '$' + (c / 100).toFixed(2);
const toOrder = () => S.products.filter(p => p.level === 'order');
function byVendor() {
  const groups = new Map();
  for (const p of toOrder()) groups.set(p.buy_from, [...(groups.get(p.buy_from) || []), p]);
  return [...groups].sort(([a], [b]) => !a - !b || a.localeCompare(b));
}
function orderRow(p) {
  const n = parseInt(p.order_quantity, 10) || 0;
  const set = q => change(p.id, {order_quantity: q ? String(q) : ''});
  const last = p.last_price_cents != null && `Last: ${money(p.last_price_cents)}`;
  return el('article', {class: 'row', 'data-id': p.id}, picture(p), words(p, last),
    el('div', {class: 'buy'},
      el('div', {class: 'qty', role: 'group', 'aria-label': `How many ${p.name}`}, el('button', {'aria-label': 'One less', onclick: () => n && set(n - 1)}, '−'),
        el('span', {}, p.order_quantity || '–'), el('button', {'aria-label': 'One more', onclick: () => set(n + 1)}, '+')),
      el('button', {class: 'primary', onclick: () => gotIt(p)}, 'Got it')));
}
function gotIt(p) {
  const quantity = p.order_quantity;
  change(p.id, {level: 'full', order_quantity: ''});
  toast(`${p.name} is Full`, 'Undo', () => change(p.id, {level: 'order', order_quantity: quantity}));
}
function listText() {
  return byVendor().map(([v, ps]) => [v || 'No vendor yet', ...ps.map(p => '- ' + (p.order_quantity ? p.order_quantity + ' x ' : '')
    + [p.name, p.detail, p.part_number].filter(Boolean).join(', '))].join('\n')).join('\n\n');
}
async function copyList() {
  try { await navigator.clipboard.writeText(listText()); toast('List copied'); } catch (e) { toast("Couldn't copy the list."); }
}
function drawOrders() {
  const n = toOrder().length;
  $('orders').replaceChildren(...(n ? [
    el('div', {class: 'listhead'}, el('p', {}, n === 1 ? '1 thing to order' : `${n} things to order`), el('button', {class: 'plain', onclick: copyList}, 'Copy list')),
    ...byVendor().map(([v, ps]) => el('section', {}, el('h2', {}, v || 'No vendor yet'), el('div', {class: 'rows'}, ps.map(orderRow))))]
    : [el('p', {class: 'nothing'}, 'Nothing to order. Tap Order on anything that runs low.')]));
}
function draw() {
  const any = S.products.length > 0, orders = toOrder().length;
  $('loading').hidden = true;
  $('empty').hidden = any;
  $('tabs').hidden = $('add').hidden = !any;
  $('shelf').hidden = !any || S.tab !== 'shelf';
  $('orders').hidden = !any || S.tab !== 'orders';
  $('order-count').hidden = !orders;
  $('order-count').textContent = orders;
  for (const t of ['shelf', 'orders']) $('tab-' + t).toggleAttribute('aria-current', S.tab === t);
  drawShelf();
  drawOrders();
}

// ---------- photos ----------
function viewer(p) {
  const strip = el('div', {class: 'strip'}, p.photos.map(id => el('img', {src: `/photos/${id}/full`, alt: p.name})));
  $('viewer').replaceChildren(strip, el('button', {class: 'close', 'aria-label': 'Close', onclick: closeSheet}, '✕'),
    p.photos.length > 1 ? el('div', {class: 'tip'}, `${p.photos.length} photos · swipe`) : '');
  openSheet($('viewer'));
}
// Shrink on the phone first so it uploads fast on cell data. If the browser can't read it, the server gets the original.
async function shrink(file) {
  try {
    const im = await createImageBitmap(file), k = Math.min(1, 1600 / Math.max(im.width, im.height));
    const c = el('canvas', {width: Math.round(im.width * k), height: Math.round(im.height * k)}), g = c.getContext('2d');
    g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);
    g.drawImage(im, 0, 0, c.width, c.height);
    im.close();
    return await new Promise(done => c.toBlob(b => done(b || file), 'image/jpeg', 0.88));
  } catch (e) { return file; }
}

// ---------- add / edit ----------
function picks(label, items, chosen, pick) {
  const box = el('div', {class: 'picks', role: 'group', 'aria-label': label});
  const show = () => box.replaceChildren(...items.map(([id, name]) => el('button', {type: 'button', 'aria-pressed': pressed(chosen === id), onclick: () => { chosen = id; pick(id); show(); }}, name)));
  show();
  return el('div', {class: 'field'}, el('span', {}, label), box);
}
function productSheet(p) {
  const adding = !p;
  const f = p ? {...p} : {name: '', detail: '', brand: '', part_number: '', vendor: '', notes: '', section_id: S.section || 0, location_id: S.locations[0].id};
  // Photos are sent when Save is tapped: `added` holds the new ones, `gone` the removed ones, `cover` the picked cover.
  let shots = (p ? p.photos : []).map(id => ({id, url: `/photos/${id}/thumb`}));
  const gone = [];
  let savedId = p && p.id, busy = false;

  const strip = el('div', {class: 'shots'});
  const drawShots = () => {
    strip.hidden = !shots.length;
    strip.replaceChildren(...shots.map((s, i) => el('div', {class: 'shot'}, el('img', {src: s.url, alt: `Photo ${i + 1}`}),
      i ? el('button', {type: 'button', onclick: () => { shots = [s, ...shots.filter(x => x !== s)]; drawShots(); }}, 'Make cover') : el('em', {}, 'Cover'),
      el('button', {type: 'button', onclick: () => { shots = shots.filter(x => x !== s); if (s.id) gone.push(s.id); drawShots(); }}, 'Remove'))));
  };
  const chooser = camera => {
    const input = el('input', {type: 'file', accept: 'image/*', hidden: true, multiple: !camera, onchange: async () => {
      for (const file of [...input.files]) { const blob = await shrink(file); shots.push({blob, url: URL.createObjectURL(blob)}); }
      input.value = ''; drawShots();
    }});
    if (camera) input.setAttribute('capture', 'environment');
    return [input, el('button', {type: 'button', class: camera ? 'primary' : 'plain', onclick: () => input.click()}, camera ? 'Take photo' : 'Choose photo')];
  };
  const field = (key, label, more = {}) => el('label', {class: 'field'}, el('span', {}, label),
    el(more.long ? 'textarea' : 'input', {value: f[key], maxLength: key === 'name' ? 120 : more.long ? 2000 : 200, autocomplete: 'off', oninput: e => { f[key] = e.target.value; }, ...(more.list ? {list: more.list} : {})}));
  const vendors = [...new Set(S.products.map(x => x.buy_from).filter(Boolean))].sort();

  const err = el('p', {class: 'err', role: 'alert', hidden: true});
  const fail = text => { err.textContent = text; err.hidden = false; };
  async function save(another) {
    if (busy) return;
    if (!f.name.trim()) return fail('Give it a name.');
    if (!f.section_id) return fail('Pick a section.');
    busy = true; err.hidden = true;
    for (const b of foot.querySelectorAll('button')) b.disabled = true;
    try {
      const values = Object.fromEntries(['name', 'detail', 'brand', 'part_number', 'vendor', 'notes', 'section_id', 'location_id'].map(k => [k, f[k]]));
      let out = savedId ? await api('PATCH', '/api/products/' + savedId, values) : await api('POST', '/api/products', values);
      savedId = out.id; keep(out);   // if a photo fails, trying again picks up from here instead of adding it twice
      while (gone.length) { out = await api('DELETE', '/api/photos/' + gone[0]); gone.shift(); keep(out); }
      for (const s of shots) if (!s.id) { out = await api('POST', `/api/products/${savedId}/photos`, s.blob); s.id = out.photos[out.photos.length - 1]; keep(out); }
      if (shots.length && out.photos[0] !== shots[0].id) { out = await api('POST', `/api/photos/${shots[0].id}/cover`); keep(out); }
      S.section = f.section_id;
      draw();
      toast(`${out.name} saved`);
      if (another) productSheet(); else closeSheet();
    } catch (e) {
      draw(); fail(e.message);
      for (const b of foot.querySelectorAll('button')) b.disabled = false;
    }
    busy = false;
  }
  async function remove() {
    if (!confirm(`Remove ${p.name} and its photos? This can't be undone.`)) return;
    try { await api('DELETE', '/api/products/' + p.id); S.products = S.products.filter(x => x.id !== p.id); draw(); closeSheet(); toast(`${p.name} removed`); } catch (e) { fail(e.message); }
  }
  const foot = el('div', {class: 'foot'}, err, el('div', {class: adding ? 'two' : ''}, adding && el('button', {class: 'plain', onclick: () => save(true)}, 'Save, add another'),
    el('button', {class: 'primary', style: adding ? '' : 'width:100%', onclick: () => save(false)}, 'Save')));

  $('sheet').replaceChildren(sheetHead(adding ? 'Add' : 'Edit'), el('div', {class: 'body'},
    el('div', {class: 'two'}, chooser(true), chooser(false)), strip,
    field('name', 'Name'),
    picks('Section', S.sections.map(s => [s.id, s.name]), f.section_id, id => { f.section_id = id; }),
    picks('Where it lives', S.locations.map(l => [l.id, l.name]), f.location_id, id => { f.location_id = id; }),
    el('details', {open: !adding}, el('summary', {}, 'More (optional)'), el('div', {class: 'body'}, field('detail', 'Short detail, like "Cat6 plenum blue, 1000 ft"'),
      field('vendor', 'Buy it from', {list: 'vendors'}), field('brand', 'Brand'), field('part_number', 'Part number'), field('notes', 'Notes', {long: true}),
      el('datalist', {id: 'vendors'}, vendors.map(v => el('option', {value: v}))))),
    !adding && el('button', {class: 'danger', onclick: remove}, 'Remove this product')), foot);
  drawShots();
  openSheet($('sheet'));
  $('sheet').scrollTop = 0;
}

// ---------- menu and sections ----------
function menuSheet() {
  $('sheet').replaceChildren(sheetHead('Menu'), el('div', {class: 'body'},
    el('button', {class: 'plain', onclick: sectionsSheet}, 'Edit sections'),
    el('button', {class: 'plain', onclick: async () => { await fetch('/auth/logout', {method: 'POST'}); location.href = '/auth/login'; }}, 'Sign out'),
    el('small', {}, `${SHED.email} · SheepShed v${SHED.version}`)));
  openSheet($('sheet'));
}
function sectionsSheet() {
  const err = el('p', {class: 'err', role: 'alert', hidden: true}), list = el('div', {class: 'field'}), fresh = el('input', {maxLength: 40, 'aria-label': 'New section', placeholder: 'New section'});
  const run = async job => {
    err.hidden = true;
    try { S.sections = await job(); draw(); show(); return true; } catch (e) { err.textContent = e.message; err.hidden = false; show(); }
  };
  const move = (i, by) => { const ids = S.sections.map(s => s.id); ids.splice(i + by, 0, ids.splice(i, 1)[0]); run(() => api('PUT', '/api/sections/order', {ids})); };
  const show = () => list.replaceChildren(...S.sections.map((s, i) => el('div', {class: 'secrow'},
    el('input', {value: s.name, maxLength: 40, 'aria-label': `Name of ${s.name}`, onchange: e => run(() => api('PATCH', '/api/sections/' + s.id, {name: e.target.value}))}),
    el('button', {'aria-label': `Move ${s.name} up`, disabled: i === 0, onclick: () => move(i, -1)}, '↑'),
    el('button', {'aria-label': `Move ${s.name} down`, disabled: i === S.sections.length - 1, onclick: () => move(i, 1)}, '↓'))));
  show();
  $('sheet').replaceChildren(sheetHead('Sections'), el('div', {class: 'body'}, list, err,
    el('div', {class: 'addrow'}, fresh, el('button', {class: 'primary', onclick: async () => { if (await run(() => api('POST', '/api/sections', {name: fresh.value}))) fresh.value = ''; }}, 'Add'))));
}

$('tab-shelf').onclick = () => { S.tab = 'shelf'; draw(); scrollTo(0, 0); };
$('tab-orders').onclick = () => { S.tab = 'orders'; draw(); scrollTo(0, 0); };
$('search').oninput = drawShelf;
$('add').onclick = $('add-first').onclick = () => productSheet();
$('menu-button').onclick = menuSheet;
// Back on screen after a while: show what's true now, unless something is open or still saving.
document.addEventListener('visibilitychange', () => { if (!document.hidden && !$('sheet').open && !$('viewer').open) Promise.all(saving.values()).then(load).catch(() => {}); });
const start = () => load().catch(e => { $('loading').replaceChildren(e.message.replace(" That wasn't saved.", ''), el('br'), el('br'), el('button', {class: 'plain', onclick: start}, 'Try again')); });
start();
