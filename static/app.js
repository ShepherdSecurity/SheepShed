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
  if (!r.ok) throw Object.assign(new Error(typeof j.detail === 'string' ? j.detail : "That didn't save. Check it and try again."), {status: r.status});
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

const levels = (p, then = () => {}) => el('div', {class: 'levels', role: 'group', 'aria-label': `How much ${p.name}`}, LEVELS.map(([k, label]) =>
  el('button', {'data-level': k, 'aria-pressed': pressed(p.level === k), onclick: () => { if (product(p.id).level !== k) { change(p.id, {level: k}); then(); } }}, label)));
const shelfRow = p => el('article', {class: 'row', 'data-id': p.id}, picture(p), words(p, placesUsed() && placeName(p.location_id)), levels(p));
function matches(p) {
  const text = [p.name, p.detail, p.brand, p.part_number, p.buy_from, p.notes, ...p.barcodes].join(' ').toLowerCase();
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
const shortDate = d => { const [y, m, day] = d.split('-').map(Number); return new Date(y, m - 1, day).toLocaleDateString('en-US', {month: 'short', day: 'numeric', ...(y === new Date().getFullYear() ? {} : {year: 'numeric'})}); };
const bought = x => [x.vendor, x.bought_on && shortDate(x.bought_on), x.unit_price_cents != null && money(x.unit_price_cents)].filter(Boolean).join(' · ');
// "Last: ADI · Dec 12 · $189.00", the Reorder link and what came before. With `remove`, a wrong one can be taken off.
function pastBuys(p, remove) {
  if (!p.purchases.length) return null;
  const [last, ...older] = p.purchases;
  const line = (x, text) => el('div', {class: 'code'}, el('span', {}, text), remove ? el('button', {type: 'button', 'aria-label': `Remove purchase ${bought(x)}`, onclick: () => remove(x)}, 'Remove') : '');
  return el('div', {class: 'history'}, line(last, 'Last: ' + bought(last)),
    last.url ? el('a', {class: 'plain reorder', href: last.url, target: '_blank', rel: 'noopener noreferrer'}, 'Reorder') : '',
    older.length ? el('details', {}, el('summary', {}, `Before that (${older.length})`), older.map(x => line(x, bought(x)))) : '');
}
function orderRow(p) {
  const n = parseInt(p.order_quantity, 10) || 0;
  const set = q => change(p.id, {order_quantity: q ? String(q) : ''});
  const last = p.purchases.length && 'Last: ' + bought(p.purchases[0]);
  return el('article', {class: 'row', 'data-id': p.id}, picture(p), words(p, last),
    el('div', {class: 'buy'},
      p.purchases.length && p.purchases[0].url ? el('a', {class: 'plain reorder', href: p.purchases[0].url, target: '_blank', rel: 'noopener noreferrer'}, 'Reorder') : '',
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
function picks(label, items, chosen, pick, check) {
  const box = el('div', {class: 'picks', role: 'group', 'aria-label': label});
  const show = () => box.replaceChildren(...items.map(([id, name]) => el('button', {type: 'button', 'aria-pressed': pressed(chosen === id), onclick: () => { chosen = id; pick(id); show(); }}, name)));
  show();
  return el('div', {class: 'field'}, el('span', {}, label, check), box);
}
const TEXTS = ['name', 'detail', 'brand', 'part_number', 'vendor', 'notes'];
const vendors = () => el('datalist', {id: 'vendors'}, [...new Set(S.products.map(x => x.buy_from).filter(Boolean))].sort().map(v => el('option', {value: v})));

// One product's form, used for adding, editing and reviewing what the AI read. Returns the form and its save().
// Photos are sent when Save is tapped: `shots` holds them all, cover first; new ones have a blob, saved ones an id.
function editor(p, draft = {}) {
  const f = {name: '', detail: '', brand: '', part_number: '', vendor: '', notes: '', level: 'full', section_id: S.section || 0, location_id: S.place || S.locations[0].id, barcode: '', ...(p || draft.fields)};
  let shots = p ? p.photos.map(id => ({id, url: `/photos/${id}/thumb`})) : draft.shots || [];
  const gone = [], unsure = new Set(draft.unsure || []);
  let savedId = p && p.id;

  const strip = el('div', {class: 'shots'});
  const drawShots = () => {
    strip.hidden = !shots.length;
    strip.replaceChildren(...shots.map((s, i) => el('div', {class: 'shot'}, el('img', {src: s.url, alt: `Photo ${i + 1}`}),
      i ? el('button', {type: 'button', onclick: () => { shots = [s, ...shots.filter(x => x !== s)]; drawShots(); }}, 'Make cover') : el('em', {}, 'Cover'),
      el('button', {type: 'button', onclick: () => { shots = shots.filter(x => x !== s); if (s.id) gone.push(s.id); drawShots(); }}, 'Remove'))));
  };
  const addShots = files => files.forEach(blob => shots.push({blob, url: URL.createObjectURL(blob)})) || drawShots();

  // Pictures from online are only offered. Tapping one makes it the cover.
  const online = el('div', {class: 'online', hidden: true});
  async function findOnline() {
    online.hidden = false;
    online.replaceChildren(el('p', {class: 'muted', role: 'status'}, 'Looking for a picture online…'));
    try {
      const {pictures} = await api('POST', '/api/ai/pictures', {name: f.name, brand: f.brand, part_number: f.part_number, ...(f.barcode ? {barcode: f.barcode} : p && p.barcodes[0] ? {barcode: p.barcodes[0]} : {})});
      if (!pictures.length) return online.replaceChildren(el('p', {class: 'muted'}, 'No picture found online.'));
      online.replaceChildren(el('span', {}, 'From online: tap the right one'), el('div', {class: 'shots'}, pictures.map(x => {
        const blob = fromBase64(x.jpeg), url = URL.createObjectURL(blob);
        return el('button', {type: 'button', class: 'offer', 'aria-label': `Use the picture from ${x.site}`, onclick: e => { shots.unshift({blob, url}); e.currentTarget.remove(); drawShots(); }}, el('img', {src: url, alt: ''}), el('small', {}, x.site));
      })));
    } catch (e) { online.replaceChildren(el('p', {class: 'muted'}, e.message)); }
  }

  const check = key => unsure.has(key) && el('em', {class: 'check'}, 'Check this');
  const field = (key, label, more = {}) => el('label', {class: 'field'}, el('span', {}, label, check(key)),
    el(more.long ? 'textarea' : 'input', {value: f[key], maxLength: key === 'name' ? 120 : more.long ? 2000 : 200, autocomplete: 'off', 'data-field': key, oninput: e => { f[key] = e.target.value; }, ...(more.list ? {list: more.list} : {})}));
  const codes = el('div', {class: 'codes'});
  const drawCodes = () => codes.replaceChildren(...(p ? p.barcodes : [f.barcode].filter(Boolean)).map(code => el('div', {class: 'code'}, el('span', {}, 'Barcode ' + code),
    el('button', {type: 'button', 'aria-label': `Remove barcode ${code}`, onclick: async () => {
      if (!p) { f.barcode = ''; return drawCodes(); }
      try { p = await api('POST', `/api/products/${p.id}/barcodes/remove`, {code}); keep(p); drawCodes(); } catch (e) { toast(e.message); }
    }}, 'Remove'))));
  drawShots(); drawCodes();

  const form = el('div', {class: 'body'},
    !draft.review && el('div', {class: 'two'}, chooser(true, addShots), chooser(false, addShots)), strip, online,
    el('button', {type: 'button', class: 'plain', onclick: () => f.name.trim() || f.part_number.trim() || f.barcode ? findOnline() : toast('Give it a name first.')}, 'Find a picture online'),
    field('name', 'Name'),
    picks('Section', S.sections.map(s => [s.id, s.name]), f.section_id, id => { f.section_id = id; }, check('section')),
    !p && picks('How much is there', LEVELS, f.level, k => { f.level = k; }),
    picks('Where it lives', S.locations.map(l => [l.id, l.name]), f.location_id, id => { f.location_id = id; }),
    el('details', {open: !!p || ['detail', 'brand', 'part_number'].some(k => f[k] || unsure.has(k))}, el('summary', {}, 'More (optional)'), el('div', {class: 'body'}, field('detail', 'Short detail, like "Cat6 plenum blue, 1000 ft"'),
      field('vendor', 'Buy it from', {list: 'vendors'}), field('brand', 'Brand'), field('part_number', 'Part number'), field('notes', 'Notes', {long: true}))), codes);

  const problem = () => !f.name.trim() ? 'Give it a name.' : !f.section_id ? 'Pick a section.' : '';
  async function save() {
    const values = Object.fromEntries([...TEXTS, 'section_id', 'location_id'].map(k => [k, f[k]]));
    let out = savedId ? await api('PATCH', '/api/products/' + savedId, values)
      : await api('POST', '/api/products', {...values, level: f.level, ...(f.barcode ? {barcode: f.barcode} : {})});
    savedId = out.id; keep(out);   // if a photo fails, trying again picks up from here instead of adding it twice
    while (gone.length) { out = await api('DELETE', '/api/photos/' + gone[0]); gone.shift(); keep(out); }
    for (const s of shots) if (!s.id) { out = await api('POST', `/api/products/${savedId}/photos`, s.blob); s.id = out.photos[out.photos.length - 1]; keep(out); }
    if (shots.length && out.photos[0] !== shots[0].id) { out = await api('POST', `/api/photos/${shots[0].id}/cover`); keep(out); }
    S.section = f.section_id;
    return out;
  }
  return {form, save, problem, findOnline, fields: f, shots: () => shots};
}
const fromBase64 = b => new Blob([Uint8Array.from(atob(b), c => c.charCodeAt(0))], {type: 'image/jpeg'});
const toBase64 = blob => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result.split(',')[1]); r.onerror = no; r.readAsDataURL(blob); });

// A camera or gallery button. `use` gets the shrunk pictures.
function chooser(camera, use, label) {
  const input = el('input', {type: 'file', accept: 'image/*', hidden: true, multiple: !camera, onchange: async () => {
    const files = [...input.files]; input.value = '';
    use(await Promise.all(files.map(shrink)));
  }});
  if (camera) input.setAttribute('capture', 'environment');
  return [input, el('button', {type: 'button', class: camera ? 'primary' : 'plain', onclick: () => input.click()}, label || (camera ? 'Take photo' : 'Choose photo'))];
}

// The bar at the bottom of a sheet: runs one job at a time and shows what went wrong.
function footer(...buttons) {
  const err = el('p', {class: 'err', role: 'alert', hidden: true});
  const foot = el('div', {class: 'foot'}, err, el('div', {class: 'acts'}, buttons.filter(Boolean).map(([label, kind, job]) => el('button', {class: kind, onclick: async () => {
    err.hidden = true;
    for (const b of foot.querySelectorAll('button')) b.disabled = true;
    try { await job(); } catch (e) { draw(); err.textContent = e.message; err.hidden = false; }
    for (const b of foot.querySelectorAll('button')) b.disabled = false;
  }}, label))));
  return foot;
}
function showSheet(title, ...parts) {
  $('sheet').replaceChildren(sheetHead(title), ...parts.filter(Boolean));
  openSheet($('sheet'));
  $('sheet').scrollTop = 0;
}

function productSheet(p, draft) {
  const ed = editor(p, draft);
  const save = async another => {
    if (ed.problem()) throw new Error(ed.problem());
    const out = await ed.save();
    draw();
    toast(`${out.name} saved`);
    if (another) productSheet(); else closeSheet();
  };
  const remove = async () => {
    if (!confirm(`Remove ${p.name} and its photos? This can't be undone.`)) return;
    try { await api('DELETE', '/api/products/' + p.id); S.products = S.products.filter(x => x.id !== p.id); draw(); closeSheet(); toast(`${p.name} removed`); } catch (e) { toast(e.message); }
  };
  const past = el('div', {class: 'body'});
  const forget = async x => {
    if (!confirm(`Remove the purchase ${bought(x)}?`)) return;
    try { p = await api('DELETE', '/api/purchases/' + x.id); keep(p); draw(); drawPast(); } catch (e) { toast(e.message); }
  };
  const drawPast = () => { past.hidden = !p.purchases.length; past.replaceChildren(...[pastBuys(p, forget)].filter(Boolean)); };
  if (p) drawPast();
  showSheet(p ? 'Edit' : 'Add', draft && draft.notice && el('p', {class: 'notice'}, draft.notice), ed.form, vendors(), p && past, p && el('div', {class: 'body'}, el('button', {class: 'danger', onclick: remove}, 'Remove this product')),
    footer(!p && ['Save, add another', 'plain', () => save(true)], ['Save', 'primary', () => save(false)]));
}

// ---------- snap or scan to add ----------
function addSheet() {
  const reading = files => snapSheet(files);
  showSheet('Add', el('div', {class: 'body ways'},
    el('button', {class: 'primary big', onclick: scan}, 'Scan a barcode'),
    el('div', {}, chooser(true, reading, 'Snap a photo')),
    el('div', {class: 'two'}, el('div', {}, chooser(false, reading, 'Use my photos')), el('button', {class: 'plain', onclick: () => productSheet()}, 'Type it in')),
    el('p', {class: 'muted'}, 'Snap the label, the bag or a whole shelf. It fills in the details for you to check.'),
    S.products.length ? el('button', {class: 'plain', onclick: receiptSheet}, 'Scan a receipt') : ''));
}
const MOST = 6;
function snapSheet(blobs) {
  let shots = [];
  const strip = el('div', {class: 'shots'});
  const take = more => {
    if (shots.length + more.length > MOST) toast(`Up to ${MOST} photos at a time.`);
    shots.push(...more.slice(0, MOST - shots.length).map(blob => ({blob, url: URL.createObjectURL(blob)})));
    show();
  };
  const show = () => strip.replaceChildren(...shots.map(s => el('div', {class: 'shot'}, el('img', {src: s.url, alt: ''}), el('button', {onclick: () => { shots = shots.filter(x => x !== s); show(); }}, 'Remove'))));
  take(blobs);
  showSheet('Photos', el('div', {class: 'body'}, strip, el('div', {class: 'two'}, el('div', {}, chooser(true, take, 'Take another')), el('div', {}, chooser(false, take, 'Choose more')))),
    footer(['Fill it in for me', 'primary', () => { if (!shots.length) throw new Error('Take a photo first.'); return readPhotos(shots, ''); }]));
  $('sheet').querySelector('.two .primary').className = 'plain';
}
async function readPhotos(shots, barcode) {
  const waiting = el('p', {class: 'nothing', role: 'status'}, 'Reading it…');
  showSheet('Add', el('div', {class: 'body'}, shots.length ? el('div', {class: 'shots'}, shots.map(s => el('div', {class: 'shot'}, el('img', {src: s.url, alt: ''})))) : '', waiting));
  let items = [], notice = '';
  try { ({items} = await api('POST', '/api/ai/read', {photos: await Promise.all(shots.map(s => toBase64(s.blob))), ...(barcode ? {barcode} : {})})); } catch (e) { notice = e.message; }
  if (!waiting.isConnected) return;   // closed while it was reading
  const own = i => i.photos.map(n => ({...shots[n]}));
  if (!items.length) return productSheet(null, {fields: {barcode}, shots: shots.map(s => ({...s})), notice: notice || "Couldn't tell what that is. Fill in the name and it's saved with your photo."});
  reviewSheet(items.map(i => ({...i, shots: own(i)})));
}
function reviewSheet(items) {
  const cards = items.map(item => {
    const {name, detail, brand, part_number, barcode, unsure} = item;
    const card = {item, skip: false, same: item.same_as && product(item.same_as)};
    card.ed = editor(null, {review: true, unsure, shots: item.shots, fields: {name, detail, brand, part_number, barcode, section_id: item.section_id}});
    card.box = el('section', {class: 'card'});
    card.show = () => {
      const heading = card.ed.fields.name || 'Not sure what this is';
      if (card.skip) card.box.replaceChildren(el('div', {class: 'code'}, el('span', {}, `Skipping ${heading}`), el('button', {onclick: () => { card.skip = false; card.show(); }}, 'Put back')));
      else if (card.same) card.box.replaceChildren(el('div', {class: 'same'}, card.same.photos.length ? el('img', {src: `/photos/${card.same.photos[0]}/thumb`, alt: ''}) : '', el('p', {}, 'Same as ', el('b', {}, card.same.name), '?')),
        el('div', {class: 'two'}, el('button', {class: 'primary', 'aria-pressed': pressed(card.yes), onclick: () => { card.yes = true; card.show(); }}, card.yes ? 'Yes ✓' : 'Yes, same thing'), el('button', {class: 'plain', onclick: () => { card.same = null; card.yes = false; card.show(); }}, "No, it's new")));
      else card.box.replaceChildren(card.ed.form, items.length > 1 ? el('div', {class: 'body'}, el('button', {class: 'danger', onclick: () => { card.skip = true; card.show(); }}, 'Skip this one')) : '');
    };
    card.show();
    return card;
  });
  const save = async () => {
    const todo = cards.filter(c => !c.skip && !c.done);
    for (const c of todo) {
      const problem = c.same ? (c.yes ? '' : `Is it the same as ${c.same.name}?`) : c.ed.problem();
      if (problem) { c.box.scrollIntoView({behavior: 'smooth'}); throw new Error(problem); }
    }
    let last;
    for (const c of todo) {
      last = c.same ? await linkTo(c.same, c.item) : await c.ed.save();
      c.done = true;
      c.box.replaceChildren(el('p', {class: 'muted'}, `${last.name} ✓`));
    }
    draw();
    if (cards.length === 1 && cards[0].same) return quickSheet(last);
    if (last) toast(todo.length === 1 ? `${last.name} saved` : `${todo.length} saved`);
    closeSheet();
  };
  showSheet(items.length === 1 ? 'Check it' : `Check these ${items.length}`, ...cards.map(c => c.box), vendors(), footer(['Save', 'primary', save]));
  // A few at a time look for their own picture; with a whole shelf the button is there for the ones that need it.
  if (items.length <= 3) for (const c of cards) if (!c.same && (c.item.part_number || c.item.barcode)) c.ed.findOnline();
}
// "Same as ...": put the new barcode on the product we have, and a photo if it has none. Never a second copy.
async function linkTo(p, item) {
  let out = p;
  if (item.barcode && !p.barcodes.includes(item.barcode)) out = await api('POST', `/api/products/${p.id}/barcodes`, {code: item.barcode});
  if (!out.photos.length && item.shots[0]) out = await api('POST', `/api/products/${p.id}/photos`, item.shots[0].blob);
  keep(out);
  return out;
}
// ---------- receipts: where the last ones came from ----------
// A long screenshot is cut into pieces instead of squeezed, so the small print stays readable.
async function receiptPages(file) {
  let im;
  try { im = await createImageBitmap(file); } catch (e) { return [file]; }
  const k = Math.min(1, 1100 / im.width, 1600 * 4 / im.height), tall = Math.round(im.height * k), pages = [];
  for (let top = 0; top === 0 || top < tall - 80; top += 1520) {
    const c = el('canvas', {width: Math.round(im.width * k), height: Math.min(1600, tall - top)}), g = c.getContext('2d');
    g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);
    g.drawImage(im, 0, -top, c.width, tall);
    pages.push(await new Promise(done => c.toBlob(done, 'image/jpeg', 0.88)));
  }
  im.close();
  return pages;
}
function receiptSheet(problem) {
  const pick = (label, kind, more) => {
    const input = el('input', {type: 'file', hidden: true, onchange: () => { const files = [...input.files]; input.value = ''; if (files.length) readReceipt(files); }, ...more});
    if (more.capture) input.setAttribute('capture', more.capture);
    return [input, el('button', {type: 'button', class: kind, onclick: () => input.click()}, label)];
  };
  showSheet('Receipt', typeof problem === 'string' && el('p', {class: 'notice', role: 'alert'}, problem), el('div', {class: 'body ways'},
    el('div', {}, pick('Screenshot or PDF', 'primary big', {accept: 'image/*,application/pdf', multiple: true})),
    el('div', {}, pick('Take a photo', 'primary', {accept: 'image/*', capture: 'environment'})),
    el('p', {class: 'muted'}, "A receipt or order confirmation. What matches your shelf is marked Full, with where and what you paid. The picture isn't kept.")));
}
async function readReceipt(files) {
  const waiting = el('p', {class: 'nothing', role: 'status'}, 'Reading the receipt…');
  showSheet('Receipt', el('div', {class: 'body'}, waiting));
  let got;
  try {
    const pdf = files.find(f => f.type === 'application/pdf' || /\.pdf$/i.test(f.name));
    if (pdf && files.length > 1) throw new Error('Pick one PDF by itself.');
    if (pdf && pdf.size > 4500000) throw new Error('That PDF is too big. Screenshot the order instead.');
    const pages = pdf ? [] : (await Promise.all(files.map(receiptPages))).flat();
    if (pages.length > 8) throw new Error("That's too long to read at once. Send it in two goes.");
    got = await api('POST', '/api/ai/receipt', {pages: await Promise.all(pages.map(toBase64)), ...(pdf ? {pdf: await toBase64(pdf)} : {})});
  } catch (e) { if (waiting.isConnected) receiptSheet(e.message.replace(" That wasn't saved.", '')); return; }
  if (waiting.isConnected) receiptReview(got);
}
function receiptReview(got) {
  const today = new Date(), iso = [today.getFullYear(), today.getMonth() + 1, today.getDate()].map(n => String(n).padStart(2, '0')).join('-');
  const check = () => el('em', {class: 'check'}, 'Check this');
  const head = (label, value, more, flag) => { const input = el('input', {value, autocomplete: 'off', ...more}); return {input, box: el('label', {class: 'field'}, el('span', {}, label, flag && check()), input)}; };
  const vendor = head('Vendor', got.vendor, {maxLength: 200, list: 'vendors'}, !got.vendor);
  const date = head('Date', got.bought_on || iso, {type: 'date'}, !got.bought_on);
  const number = head('Order number', got.order_number, {maxLength: 100});
  const choices = S.products.map(p => [p.id, [p.name, p.detail].filter(Boolean).join(' · ')]);
  const lines = got.lines.map(x => {
    const tick = el('input', {type: 'checkbox', checked: !!x.product_id});
    const which = el('select', {'aria-label': `Which product is ${x.text || x.name}`}, el('option', {value: ''}, 'Not on the shelf'), choices.map(([id, name]) => el('option', {value: String(id)}, name)));
    which.value = x.product_id ? String(x.product_id) : '';
    which.onchange = () => { tick.checked = !!which.value; };
    const qty = el('input', {value: x.quantity, inputMode: 'numeric', maxLength: 20, 'aria-label': 'Quantity'});
    const price = el('input', {value: x.unit_price_cents == null ? '' : (x.unit_price_cents / 100).toFixed(2), inputMode: 'decimal', 'aria-label': 'Price each'});
    const box = el('section', {class: 'line'},
      el('label', {class: 'tick'}, tick, el('span', {}, el('b', {}, x.text || x.name), x.part_number ? el('small', {}, x.part_number) : '')),
      el('label', {class: 'field'}, el('span', {}, 'Product', (!x.sure || x.unsure.length > 0) && check()), which),
      el('div', {class: 'two'}, el('label', {class: 'field'}, el('span', {}, 'Quantity'), qty), el('label', {class: 'field'}, el('span', {}, 'Price each'), price)));
    return {x, tick, which, qty, price, box};
  });
  let again = false;
  const save = async () => {
    const chosen = lines.filter(l => l.tick.checked);
    if (!vendor.input.value.trim()) throw new Error('Type where it came from.');
    if (!date.input.value) throw new Error('Pick the date.');
    if (!chosen.length) throw new Error('Tick at least one line.');
    const body = chosen.map(l => {
      if (!l.which.value) { l.box.scrollIntoView({behavior: 'smooth'}); throw new Error(`Pick the product for "${l.x.text || l.x.name}", or untick it.`); }
      const typed = l.price.value.replace(/[$, ]/g, '');
      if (typed && !/^\d*\.?\d*$/.test(typed)) throw new Error('A price is just a number, like 12.50.');
      const cents = Math.round(parseFloat(typed) * 100);
      return {product_id: Number(l.which.value), text: l.x.text, quantity: l.qty.value, url: l.x.url, ...(Number.isFinite(cents) ? {unit_price_cents: cents} : {})};
    });
    let out;
    try {
      await Promise.all(saving.values());   // a level tapped a moment ago must not land on top of this
      out = await api('POST', '/api/receipts', {vendor: vendor.input.value, bought_on: date.input.value, order_number: number.input.value, lines: body, again});
    } catch (e) {
      if (e.status === 409) { again = true; $('sheet').querySelector('.foot .primary').textContent = 'Save anyway'; }
      throw e;
    }
    out.products.forEach(keep);
    draw();
    toast(out.products.length === 1 ? `${out.products[0].name} is Full` : `${out.products.length} are Full`);
    closeSheet();
  };
  showSheet('Check the receipt', got.saved_before ? el('p', {class: 'notice'}, `This order looks like it's already saved (${shortDate(got.saved_before)}).`) : null,
    el('div', {class: 'body'}, vendor.box, el('div', {class: 'two'}, date.box, number.box), lines.map(l => l.box)), vendors(), footer(['Save', 'primary', save]));
}

// After a scan: just the picture and the three buttons.
function quickSheet(p) {
  const show = () => {
    const now = product(p.id);
    showSheet(now.name, el('div', {class: 'body quick'}, now.photos.length ? el('img', {src: `/photos/${now.photos[0]}/full`, alt: ''}) : '', now.detail && el('p', {class: 'muted'}, now.detail), levels(now, show), pastBuys(now)),
      footer(['Edit', 'plain', () => productSheet(product(p.id))], ['Scan another', 'primary', scan]));
  };
  show();
}

// ---------- the barcode scanner ----------
// Same rule as logic/barcodes.py tidy(). Change both together.
function tidyCode(code) {
  code = code.trim();
  const d = code.replace(/[ -]/g, '');
  if (!/^\d+$/.test(d)) return code;
  return d.length === 12 ? '0' + d : d.length === 14 && d[0] === '0' ? d.slice(1) : d;
}
let reader;   // finds barcodes in a picture: [{text, retail}]. The phone's own reader if it has one, else the one we ship.
async function getReader() {
  const retail = ['ean_13', 'ean_8', 'upc_a', 'upc_e'], other = ['itf', 'code_128', 'code_39'];
  try {
    const have = await BarcodeDetector.getSupportedFormats();
    if (retail.every(f => have.includes(f))) {
      const d = new BarcodeDetector({formats: [...retail, ...other].filter(f => have.includes(f))});
      return async canvas => (await d.detect(canvas)).map(b => ({text: b.rawValue, retail: retail.includes(b.format)}));
    }
  } catch (e) { /* not on this browser */ }
  if (!window.ZXingWASM) await new Promise((ok, no) => document.head.append(el('script', {src: '/zxing-reader.js?v=3.1.9', onload: ok, onerror: () => no(new Error("The scanner didn't load. Check your connection."))})));
  ZXingWASM.prepareZXingModule({overrides: {locateFile: (path, prefix) => path.endsWith('.wasm') ? '/zxing_reader.wasm?v=3.1.9' : prefix + path}});
  return async canvas => (await ZXingWASM.readBarcodes(canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height), {formats: ['EANUPC', 'ITF', 'Code128', 'Code39'], maxNumberOfSymbols: 6}))
    .filter(b => b.isValid).map(b => ({text: b.text, retail: b.symbology === 'EANUPC' || /^(EAN|UPC)/.test(b.format)}));
}
async function scan() {
  const video = el('video', {playsInline: true, muted: true, autoplay: true}), tip = el('p', {class: 'tip', role: 'status'}, 'Starting the camera…');
  const torch = el('button', {class: 'torch', hidden: true, 'aria-pressed': 'false'}, 'Light');
  if ($('sheet').open) { $('sheet').close(); $('sheet').replaceChildren(); history.replaceState({sheet: 'viewer'}, ''); $('viewer').showModal(); } else openSheet($('viewer'));
  $('viewer').replaceChildren(video, el('div', {class: 'aim'}), el('button', {class: 'close', 'aria-label': 'Close', onclick: closeSheet}, '✕'), torch, tip);
  let stream;
  const stop = () => stream && stream.getTracks().forEach(t => t.stop());
  const open = () => video.isConnected;
  try {
    stream = await navigator.mediaDevices.getUserMedia({video: {facingMode: 'environment', width: {ideal: 1920}, height: {ideal: 1080}}});
    if (!open()) return stop();
    video.srcObject = stream;
    await video.play();
    reader = reader || await getReader();
  } catch (e) {
    stop();
    if (open()) tip.textContent = e.name === 'NotAllowedError' ? 'SheepShed needs the camera. Allow it in the site settings, then try again.' : e.name === 'NotFoundError' || !navigator.mediaDevices ? 'No camera here. Go back and use a photo instead.' : e.message;
    return;
  }
  const track = stream.getVideoTracks()[0], can = track.getCapabilities ? track.getCapabilities() : {};
  if (can.focusMode && can.focusMode.includes('continuous')) track.applyConstraints({advanced: [{focusMode: 'continuous'}]}).catch(() => {});
  if (can.torch) { torch.hidden = false; torch.onclick = () => { const on = torch.getAttribute('aria-pressed') !== 'true'; torch.setAttribute('aria-pressed', pressed(on)); track.applyConstraints({advanced: [{torch: on}]}).catch(() => {}); }; }
  tip.textContent = 'Point it at the barcode';
  const canvas = el('canvas'), g = canvas.getContext('2d', {willReadFrequently: true});
  let last = '', since = 0;
  while (open()) {
    if (video.videoWidth) {
      canvas.width = video.videoWidth; canvas.height = video.videoHeight;
      g.drawImage(video, 0, 0);
      const seen = (await reader(canvas).catch(() => [])).map(b => ({...b, text: tidyCode(b.text)})).filter(b => b.text.length >= 4 && b.text.length <= 100);
      if (!open()) break;
      // A box often has serial and lot barcodes too. One we know wins, then the UPC; anything else has to stay in view a moment.
      const best = seen.find(b => S.products.some(p => p.barcodes.includes(b.text))) || seen.find(b => b.retail) || seen[0];
      if (best && best.text === last) {
        const known = S.products.find(p => p.barcodes.includes(best.text));
        if (known || best.retail || performance.now() - since > 1500) {
          const frame = await new Promise(done => canvas.toBlob(done, 'image/jpeg', 0.9));
          stop();
          if (!open()) return;
          if (navigator.vibrate) navigator.vibrate(60);
          $('viewer').close(); $('viewer').replaceChildren(); history.replaceState({sheet: 'sheet'}, ''); $('sheet').showModal();
          if (known) return quickSheet(known);
          const blob = await shrink(frame);
          return readPhotos([{blob, url: URL.createObjectURL(blob)}], best.text);
        }
      } else { last = best ? best.text : ''; since = performance.now(); }
    }
    await new Promise(done => setTimeout(done, 120));
  }
  stop();
}

// ---------- menu and sections ----------
function menuSheet() {
  const ai = el('p', {class: 'muted'});
  api('GET', '/api/ai/status').then(a => { ai.textContent = a.ready ? `AI this month: $${a.spent.toFixed(2)} of $${a.budget.toFixed(0)}` : 'AI: not set up yet. Everything else works.'; }).catch(() => {});
  $('sheet').replaceChildren(sheetHead('Menu'), el('div', {class: 'body'},
    el('button', {class: 'plain', onclick: sectionsSheet}, 'Edit sections'),
    window.shedAndroidLink && window.shedAndroidLink(),
    el('button', {class: 'plain', onclick: async () => { await fetch('/auth/logout', {method: 'POST'}); location.href = '/auth/login'; }}, 'Sign out'), ai,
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
$('add').onclick = $('add-first').onclick = addSheet;
$('menu-button').onclick = menuSheet;
// Back on screen after a while: show what's true now, unless something is open or still saving.
document.addEventListener('visibilitychange', () => { if (!document.hidden && !$('sheet').open && !$('viewer').open) Promise.all(saving.values()).then(load).catch(() => {}); });
const start = () => load().catch(e => { $('loading').replaceChildren(e.message.replace(" That wasn't saved.", ''), el('br'), el('br'), el('button', {class: 'plain', onclick: start}, 'Try again')); });
start();
