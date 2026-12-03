// Single-page UI. All state lives on the server; after every action we re-fetch /api/day.
const DAY_START = 7 * 60;
const DAY_END = 20 * 60;
const STATUS_FI = {
  'scheduled': 'Vuoro hyväksytty',
  'unassigned': 'Ei tekijää',
  'offered': 'Vuoro tarjottu',
  'reschedule-sent': 'Uudelleenajoitusilmoitus lähetetty',
};
const OFFER_FI = {
  pending: 'Odottaa vastausta',
  withdrawn: 'Tarjous peruttu',
};
const PET_FI = { cat: 'kissa', dog: 'koira' };

const WEEKDAY_FI = ['Su', 'Ma', 'Ti', 'Ke', 'To', 'Pe', 'La'];

let state = null;
let selectedId = null;
let currentDate = null; // null = server's default (first demo day)
let sickCleanerId = null; // cleaner shown in the sick dialog

const $ = (sel) => document.querySelector(sel);
const toMin = (t) => { const [h, m] = t.split(':').map(Number); return h * 60 + m; };
const pct = (min) => ((min - DAY_START) / (DAY_END - DAY_START)) * 100;
// Dates are ISO strings ("2026-12-07"); do the arithmetic in UTC to avoid time-zone shifts.
const parseIso = (iso) => { const [y, m, d] = iso.split('-').map(Number); return new Date(Date.UTC(y, m - 1, d)); };
const addDays = (iso, n) => { const dt = parseIso(iso); dt.setUTCDate(dt.getUTCDate() + n); return dt.toISOString().slice(0, 10); };
const fmtDate = (iso, withYear = false) => {
  const dt = parseIso(iso);
  return `${dt.getUTCDate()}.${dt.getUTCMonth() + 1}.${withYear ? dt.getUTCFullYear() : ''}`;
};
const weekday = (iso) => WEEKDAY_FI[parseIso(iso).getUTCDay()];
const fmtPeriod = (start, end) => (start === end ? fmtDate(start) : `${fmtDate(start)}–${fmtDate(end)}`);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

async function api(method, path, body) {
  const res = await fetch(path, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Virhe ${res.status}`);
  return data;
}

function toast(text, isError = false) {
  const el = $('#toast');
  el.textContent = text;
  el.className = 'toast' + (isError ? ' error' : '');
  el.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { el.hidden = true; }, 3500);
}

async function refresh() {
  state = await api('GET', `/api/day${currentDate ? `?date=${currentDate}` : ''}`);
  currentDate = state.date;
  $('#date').textContent = `${weekday(state.date)} ${fmtDate(state.date, true)}`;
  renderDays();
  renderBanner();
  renderTimeline();
  renderEvents();
  await renderPanel();
}

function renderDays() {
  $('#days').innerHTML = state.dates.map((d) => `
    <button class="${d.date === state.date ? 'active' : ''}" data-date="${d.date}">
      ${weekday(d.date)} ${fmtDate(d.date)}${d.open ? `<span class="count" title="Käyntejä ilman tekijää">${d.open}</span>` : ''}
    </button>`).join('');
}

function renderBanner() {
  const unoffered = state.visits.filter((v) => v.status === 'unassigned').length;
  const offered = state.visits.filter((v) => v.status === 'offered').length;
  const sick = state.cleaners.filter((c) => c.sick);
  const el = $('#banner');
  if (unoffered || offered) {
    el.hidden = false;
    el.className = unoffered ? 'banner' : 'banner waiting';
    el.textContent = [
      unoffered && `Ei tekijää: ${unoffered} käyntiä – klikkaa käyntiä ja valitse, kenelle vuoro tarjotaan.`,
      offered && `Vuoro tarjottu: ${offered} käyntiä odottaa siivoojan vastausta.`,
    ].filter(Boolean).join(' ');
  } else if (sick.length) {
    el.hidden = false;
    el.className = 'banner ok';
    el.textContent = 'Kaikki sairauspoissaolojen käynnit on käsitelty.';
  } else {
    el.hidden = true;
  }
}

function visitBlock(v) {
  const left = pct(toMin(v.start));
  const width = pct(toMin(v.end)) - left;
  const pets = v.customer.pets.length ? ' 🐾' : '';
  return `<div class="visit ${v.status} ${v.id === selectedId ? 'selected' : ''}" data-id="${v.id}"
            style="left:${left}%;width:${width}%" title="${esc(v.customer.name)} ${v.start}–${v.end}">
            <b>${esc(v.customer.name)}${pets}</b>${v.start}–${v.end} · ${esc(v.customer.area)}</div>`;
}

// Split visits into rows so that visits overlapping in time never share a row.
// Greedy, by start time: each visit goes to the first row that is free when it starts.
function packLanes(visits) {
  const lanes = []; // each: { end, items }
  const sorted = [...visits].sort((x, y) => toMin(x.start) - toMin(y.start) || toMin(x.end) - toMin(y.end));
  for (const v of sorted) {
    const lane = lanes.find((l) => l.end <= toMin(v.start));
    if (lane) {
      lane.items.push(v);
      lane.end = toMin(v.end);
    } else {
      lanes.push({ end: toMin(v.end), items: [v] });
    }
  }
  return lanes.map((l) => l.items);
}

function renderTimeline() {
  const ticks = [];
  for (let min = DAY_START; min <= DAY_END; min += 60) ticks.push(min);
  const tickLines = ticks.map((t) => `<div class="tick" style="left:${pct(t)}%"></div>`).join('');

  let html = `<div class="row head"><div></div><div class="track">${ticks
    .map((t) => `<span class="tick-label" style="left:${pct(t)}%">${String(t / 60).padStart(2, '0')}</span>`)
    .join('')}</div></div>`;

  const unassigned = state.visits.filter((v) => !v.cleaner_id);
  packLanes(unassigned).forEach((lane, i) => {
    // Only the first row carries the label; the rest continue it.
    const who = i === 0
      ? `<span class="name">Ei tekijää</span><span class="meta">${unassigned.length} käyntiä</span>`
      : '';
    html += `<div class="row unassigned-row ${i > 0 ? 'cont' : ''}"><div class="who">${who}</div>
      <div class="track">${tickLines}${lane.map(visitBlock).join('')}</div></div>`;
  });

  for (const c of state.cleaners) {
    const own = state.visits.filter((v) => v.cleaner_id === c.id);
    const allergies = c.allergies.length ? ` · allergia: ${c.allergies.map((a) => PET_FI[a] || a).join(', ')}` : '';
    const shiftLeft = pct(toMin(c.shift_start));
    const shiftWidth = pct(toMin(c.shift_end)) - shiftLeft;
    html += `<div class="row ${c.sick ? 'sick' : ''}">
      <div class="who">
        <span class="name">${esc(c.name)} ${c.sick
          ? `<span class="badge">Sairaana ${fmtPeriod(c.sick.start, c.sick.end)}</span>`
          : `<button class="danger" data-sick="${c.id}">Kirjaa sairaaksi</button>`}</span>
        <span class="meta">${esc(c.home_area)} · ${c.shift_start}–${c.shift_end} · max ${c.max_hours} h${allergies}</span>
      </div>
      <div class="track">${c.sick ? '' : `<div class="shift" style="left:${shiftLeft}%;width:${shiftWidth}%"></div>`}
        ${tickLines}${own.map(visitBlock).join('')}</div>
    </div>`;
  }
  $('#timeline').innerHTML = html;
}

function renderEvents() {
  $('#events').innerHTML = state.events
    .map((e) => `<li><time>${e.at}</time>${esc(e.text)}</li>`)
    .join('');
}

function reasonList(reasons) {
  return `<ul class="reasons">${reasons.map((r) => `<li class="${r.tone}">${esc(r.text)}</li>`).join('')}</ul>`;
}

// --- Visit panel: renderPanel decides which sections to show; each section is its own function ---

const cleanerName = (id) => state.cleaners.find((c) => c.id === id)?.name ?? '–';

function visitDetailsHtml(v) {
  const pets = v.customer.pets.map((p) => PET_FI[p] || p).join(', ') || 'ei';
  return `<h2>${esc(v.customer.name)}</h2>
    <span class="status ${v.status}">${STATUS_FI[v.status]}</span>
    <dl>
      <dt>Aika</dt><dd>${v.start}–${v.end}</dd>
      <dt>Palvelu</dt><dd>${esc(v.service)}</dd>
      <dt>Alue</dt><dd>${esc(v.customer.area)}</dd>
      <dt>Lemmikit</dt><dd>${pets}</dd>
      <dt>Tekijä</dt><dd>${esc(cleanerName(v.cleaner_id))}</dd>
      ${v.original_cleaner_id !== v.cleaner_id ? `<dt>Alun perin</dt><dd>${esc(cleanerName(v.original_cleaner_id))}</dd>` : ''}
      ${v.customer.notes ? `<dt>Huom.</dt><dd>${esc(v.customer.notes)}</dd>` : ''}
    </dl>`;
}

function statusInfoHtml(v, pendingCount) {
  if (v.status === 'unassigned') {
    return '<div class="info">Valitse, kenelle vuoro tarjotaan. Voit valita useita: ensimmäinen, joka hyväksyy vuoron sovelluksessaan, saa sen.</div>';
  }
  if (v.status === 'offered') {
    return `<div class="info">Vuoro tarjottu ${pendingCount} siivoojalle. Ensimmäinen, joka hyväksyy vuoron sovelluksessaan, saa sen.</div>`;
  }
  return '';
}

// Offers sent so far: open ones first (best match first), each open one can be withdrawn.
function offerListHtml(offers) {
  if (!offers.length) return '';
  const order = { pending: 0, withdrawn: 1 };
  const sorted = [...offers].sort((x, y) => order[x.status] - order[y.status] || y.score - x.score);
  return `<h3>Tarjoukset</h3>
    ${sorted.map((o) => `
      <div class="cand offer-${o.status}">
        <div class="top">
          <strong>${esc(o.cleaner_name)}</strong>
          <span class="offer-status">${OFFER_FI[o.status]} · tarjottu ${esc(o.sent_at.slice(0, 5))}</span>
        </div>
        ${o.status === 'withdrawn' ? reasonList(o.blockers) : ''}
        ${o.status === 'pending' ? `<div class="actions">
          <button class="ghost small" data-withdraw="${o.cleaner_id}">Peru tarjous</button></div>` : ''}
      </div>`).join('')}`;
}

// Checkbox list of cleaners who could take the visit and have no open offer yet.
function offerFormHtml(v, offerable) {
  if (!offerable.length) {
    return v.status === 'offered' ? '<p class="empty">Vuoro on tarjottu kaikille, jotka voivat ottaa sen.</p>' : '';
  }
  return `<h3>${v.status === 'offered' ? 'Tarjoa myös' : 'Mahdolliset tuuraajat'}</h3>
    <form id="offer-form">
      ${offerable.map((e, i) => `
        <label class="cand pick">
          <div class="top">
            <span><input type="checkbox" name="cleaner" value="${e.cleaner_id}">
              <strong>${esc(e.cleaner_name)}</strong>${i === 0 && v.status !== 'offered' ? ' · paras' : ''}</span>
            <span class="score">pisteet ${e.score}</span>
          </div>
          ${reasonList(e.notes)}
        </label>`).join('')}
      <div class="actions">
        <button type="button" class="ghost" id="select-all">Valitse kaikki</button>
        <button type="submit" id="offer-btn" disabled>Tarjoa vuoroa valituille</button>
      </div>
    </form>`;
}

function noticeHtml(notice) {
  if (!notice) return '';
  return `<div class="sent">Kukaan ei voinut ottaa vuoroa. Järjestelmä lähetti asiakkaalle
      uudelleenajoitusilmoituksen automaattisesti klo ${esc(notice.sent_at)}.</div>
    <h3>Lähetetty ilmoitus</h3>
    <textarea readonly>${esc(notice.text)}</textarea>`;
}

// Cleaners who can't take the visit and were never offered it, with the reasons.
function excludedHtml(excluded) {
  if (!excluded.length) return '';
  return `<details><summary>Ei käytettävissä (${excluded.length})</summary>
    ${excluded.map((e) => `<div class="cand excluded"><strong>${esc(e.cleaner_name)}</strong>${reasonList(e.blockers)}</div>`).join('')}
  </details>`;
}

async function renderPanel() {
  const panel = $('#panel');
  const v = state.visits.find((x) => x.id === selectedId);
  if (!v) {
    panel.innerHTML = '<p class="empty">Valitse käynti aikajanalta.</p>';
    return;
  }
  if (v.status === 'scheduled') {
    panel.innerHTML = visitDetailsHtml(v)
      + '<p class="empty">Käynnillä on tekijä. Jos tekijä kirjataan sairaaksi, voit tarjota vuoron muille.</p>';
    return;
  }

  const data = await api('GET', `/api/visits/${v.id}`);
  if (selectedId !== v.id) return; // the user clicked another visit while this was loading

  const pendingIds = new Set(data.offers.filter((o) => o.status === 'pending').map((o) => o.cleaner_id));
  const offeredIds = new Set(data.offers.map((o) => o.cleaner_id));
  const canOffer = v.status === 'unassigned' || v.status === 'offered';

  panel.innerHTML = [
    visitDetailsHtml(v),
    statusInfoHtml(v, pendingIds.size),
    offerListHtml(data.offers),
    canOffer ? offerFormHtml(v, data.eligible.filter((e) => !pendingIds.has(e.cleaner_id))) : '',
    noticeHtml(data.notice),
    v.status !== 'reschedule-sent' ? excludedHtml(data.excluded.filter((e) => !offeredIds.has(e.cleaner_id))) : '',
  ].join('');
}

async function runAction(fn, okText) {
  try {
    await fn();
    if (okText) toast(okText);
  } catch (err) {
    toast(err.message, true);
  }
  await refresh();
}

document.addEventListener('click', async (ev) => {
  const t = ev.target.closest('[data-id], [data-date], [data-sick], [data-withdraw], #sick-cancel, #select-all, #reset');
  if (!t) return;

  if (t.dataset.sick) {
    openSickDialog(t.dataset.sick);
  } else if (t.id === 'sick-cancel') {
    $('#sick-dialog').close();
  } else if (t.dataset.date) {
    currentDate = t.dataset.date;
    selectedId = null;
    await refresh();
  } else if (t.id === 'select-all') {
    const boxes = [...document.querySelectorAll('#offer-form input[name=cleaner]')];
    const all = boxes.every((x) => x.checked);
    boxes.forEach((x) => { x.checked = !all; });
    updateOfferButton();
  } else if (t.dataset.withdraw) {
    const name = state.cleaners.find((c) => c.id === t.dataset.withdraw)?.name;
    await runAction(() => api('POST', `/api/visits/${selectedId}/offers/${t.dataset.withdraw}/withdraw`),
      `Tarjous peruttu: ${name}`);
  } else if (t.id === 'reset') {
    selectedId = null;
    await runAction(() => api('POST', '/api/reset'), 'Demo palautettu');
  } else if (t.dataset.id) {
    selectedId = t.dataset.id;
    renderTimeline();
    await renderPanel();
  }
});

// --- Offering a shift to the selected cleaners ---

function updateOfferButton() {
  const n = document.querySelectorAll('#offer-form input[name=cleaner]:checked').length;
  const btn = $('#offer-btn');
  btn.disabled = n === 0;
  btn.textContent = n ? `Tarjoa vuoroa valituille (${n})` : 'Tarjoa vuoroa valituille';
  const all = $('#select-all');
  const total = document.querySelectorAll('#offer-form input[name=cleaner]').length;
  all.textContent = n === total ? 'Poista valinnat' : 'Valitse kaikki';
}

document.addEventListener('change', (ev) => {
  if (ev.target.matches('#offer-form input[name=cleaner]')) updateOfferButton();
});

document.addEventListener('submit', async (ev) => {
  if (ev.target.id !== 'offer-form') return;
  ev.preventDefault();
  const ids = [...ev.target.querySelectorAll('input[name=cleaner]:checked')].map((x) => x.value);
  await runAction(() => api('POST', `/api/visits/${selectedId}/offers`, { cleaner_ids: ids }),
    `Vuoro tarjottu ${ids.length} siivoojalle`);
});

// --- Sick report dialog ---

function sickPeriodText() {
  const days = Number($('#sick-days').value);
  if (!Number.isInteger(days) || days < 1 || days > state.max_sick_days) {
    return `Pituuden pitää olla 1–${state.max_sick_days} päivää`;
  }
  const start = state.date;
  const end = addDays(start, days - 1);
  const period = days === 1 ? fmtDate(start, true) : `${fmtDate(start)}–${fmtDate(end, true)}`;
  return `Sairaana ${period} (${days} ${days === 1 ? 'päivä' : 'päivää'})`;
}

function openSickDialog(cleanerId) {
  sickCleanerId = cleanerId;
  const c = state.cleaners.find((x) => x.id === cleanerId);
  $('#sick-title').textContent = `Kirjaa ${c.name} sairaaksi`;
  $('#sick-start').textContent = `${weekday(state.date)} ${fmtDate(state.date, true)}`;
  $('#sick-days').max = state.max_sick_days;
  $('#sick-days').value = 1;
  $('#sick-period').textContent = sickPeriodText();
  $('#sick-dialog').showModal();
  $('#sick-days').select();
}

$('#sick-days').addEventListener('input', () => { $('#sick-period').textContent = sickPeriodText(); });

$('#sick-form').addEventListener('submit', async () => {
  // method="dialog" closes the dialog on submit; the browser has already checked min/max.
  const c = state.cleaners.find((x) => x.id === sickCleanerId);
  const days = Number($('#sick-days').value);
  const firstVisit = state.visits.find((v) => v.cleaner_id === c.id);
  try {
    const { released, notified } = await api('POST', `/api/cleaners/${c.id}/sick`, { start_date: state.date, days });
    selectedId = firstVisit?.id ?? selectedId;
    toast(`${c.name} kirjattu sairaaksi – ${released} käyntiä ilman tekijää` +
      (notified ? `, ${notified} uudelleenajoitusilmoitusta lähetetty` : ''));
  } catch (err) {
    toast(err.message, true);
  }
  await refresh();
});

refresh().catch((err) => toast(err.message, true));
