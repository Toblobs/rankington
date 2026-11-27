// web > app.js // @toblobs // 21.10.26
// for (rankington)

'use strict';

const API = window.RANKINGTON_CONFIG.apiBase.replace(/\/$/, '');
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = (v, d = 0) => Number(v || 0).toLocaleString('en-GB', { minimumFractionDigits: d, maximumFractionDigits: d });
const signed = (v, d = 1) => `${v > 0 ? '+' : ''}${fmt(v, d)}`;
const pct = v => v == null ? '—' : `${fmt(v, 1)}%`;
const date = w => w ? new Date(`${w}T12:00:00Z`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' }) : 'Start';

const colorList = ['#555891', '#79579b', '#a0529b', '#c54b90', '#e4467b', '#f94b60', '#ff554d', '#ff7800'];

const state = {
  data: null,
  models: null,
  runs: null,
  format: 'doubles',
  week: '',
  route: 'overview',
  key: '',
  actor: '',
  hidden: new Set(),
  chart: 'rating',
  draft: null,
  schedule: null,
  grid: null,
  modelPreview: null,
  weekPreview: null,
  editMatch: null,
  runId: null,
};

const icons = {
  overview: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  players: 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2 M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8 M17 4a4 4 0 0 1 0 8 M22 21v-2a4 4 0 0 0-3-3.87',
  results: 'M7 3h10v18H7z M10 7h4 M10 11h4 M10 15h4',
  predictions: 'M3 3h18v18H3z M3 9h18 M3 15h18 M9 3v18 M15 3v18',
  planner: 'M3 5h18v16H3z M7 2v6 M17 2v6 M3 10h18 M7 14h2 M13 14h4',
  attendance: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18 M8 12l3 3 5-6',
  models: 'M4 18l5-6 4 3 7-11 M3 3v18h18',
  admin: 'M9 3h6l1 4 4 2v6l-4 2-1 4H9l-1-4-4-2V9l4-2z M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6',
};

const nav = [
  ['overview', 'Overview'],
  ['players', 'Players'],
  ['results', 'Results & insights'],
  ['predictions', 'Probability grid'],
  ['planner', 'Session planner'],
  ['attendance', 'Attendance'],
  ['models', 'Models & history'],
  ['admin', 'Administration'],
];

const icon = (name, cls = 'nav-icon') => `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[name] || icons.overview}"/></svg>`;
const btn = (text, action, cls = '', attrs = '') => `<button class="button ${cls}" data-action="${action}" ${attrs}>${text}</button>`;
const badge = (text, cls = '') => `<span class="badge ${cls}">${esc(text)}</span>`;
const avatar = (p) => `<span class="avatar" style="background:${color(p.player_id || p.id)}24;color:${color(p.player_id || p.id)}">${esc(p.name.slice(0, 2).toUpperCase())}</span>`;
const name = p => state.data.players.find(x => x.id === p)?.name || p;

function color(id) {
  const players = state.data?.players || [];
  const index = Math.max(0, players.findIndex(p => p.id === id));
  const position = index / Math.max(1, players.length - 1) * (colorList.length - 1);
  const low = Math.floor(position);
  const t = position - low;
  const a = colorList[low];
  const b = colorList[Math.min(low + 1, colorList.length - 1)];
  return '#' + [1, 3, 5].map(i => Math.round(parseInt(a.slice(i, i + 2), 16) * (1 - t) + parseInt(b.slice(i, i + 2), 16) * t).toString(16).padStart(2, '0')).join('');
}

function toast(message) {
  $('#toast').textContent = message;
  $('#toast').classList.add('show');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => $('#toast').classList.remove('show'), 4500);
}

function showError(error) {
  toast(error.message || String(error));
}

async function api(path, { method = 'GET', body, auth = false, blob = false } = {}) {
  const headers = {};
  if (auth) {
    if (!state.key) throw new Error('Unlock administrator access first.');
    headers['X-API-KEY'] = state.key;
  }
  if (body && !(body instanceof FormData)) headers['Content-Type'] = 'application/json';
  const response = await fetch(API + path, {
    method,
    headers,
    body: body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    let message = `API returned ${response.status}`;
    try {
      const data = await response.json();
      message = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
    } catch {}
    if (response.status === 401 && auth) {
      state.key = '';
      state.actor = '';
      updateAdmin();
    }
    throw new Error(message);
  }
  return blob ? response.blob() : response.json();
}

function download(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
}

function modal(title, content) {
  $('#dialog-content').innerHTML = `<div class="dialog-head"><h2 id="dialog-title">${esc(title)}</h2><button class="icon-button" data-action="close-dialog" aria-label="Close dialog">×</button></div>${content}`;
  if (!$('#dialog').open) $('#dialog').showModal();
}

function closeModal() {
  $('#dialog').close();
}

function updateAdmin() {
  $('#admin-button').textContent = state.key ? 'Admin unlocked' : 'Admin access';
}

function login() {
  if (state.key) {
    modal('Administrator access', `<p>Signed in as ${esc(state.actor)}. The key is held in this tab’s memory and cleared when the page reloads.</p>${btn('Lock administrator access', 'logout', 'danger')}`);
    return;
  }
  modal('Administrator access', `<p>Public results are open to everyone. Enter an administrator API key to manage sessions, publish results and change models.</p><form id="login-form"><label>API key<input type="password" name="key" autocomplete="off" required autofocus></label><div class="form-actions"><button class="button primary">Unlock access</button></div><p class="section-note">Your key stays in this tab’s memory. It is sent only to the configured Rankington API.</p></form>`);
}

async function refresh() {
  const [data, models, runs, health] = await Promise.all([
    api('/snapshot' + (state.runId ? '?run_id=' + encodeURIComponent(state.runId) : '')),
    api('/models'),
    api('/runs'),
    api('/health'),
  ]);
  state.data = data;
  state.models = models;
  state.runs = runs;
  $('#api-status').textContent = 'Club data connected';
  $('#status-dot').className = 'good';
  if (!state.week || !data.weeks.some(w => w.week === state.week)) {
    state.week = data.weeks.at(-1)?.week || '';
  }
  $('#notice').textContent = state.runId
    ? 'Viewing a rating run archive.'
    : health.preview
      ? 'This is a preview version of the application.'
      : '';
  render();
}

const selectedWeek = () => state.week;

function rows(format = state.format, week = selectedWeek()) {
  return state.data.ratings.filter(r => r.format === format && r.week === week);
}

function board() {
  const found = rows();
  const registered = state.data.players.filter(p => !p.archived && (!state.week || p.joined_after_week < selectedWeek()));
  return registered
    .map(p => found.find(r => r.player_id === p.id) || {
      player_id: p.id,
      name: p.name,
      end_rating: 1000,
      leaderboard_score: 1000,
      attendance_penalty: 0,
      delta: 0,
      games: 0,
      wins: 0,
      losses: 0,
      expected_wins: 0,
      total_games: 0,
      total_wins: 0,
      total_losses: 0,
      win_percentage: null,
      provisional: true,
    })
    .sort((a, b) => b.leaderboard_score - a.leaderboard_score || a.name.localeCompare(b.name))
    .map((p, i, all) => ({ ...p, rank: all.findIndex(q => q.leaderboard_score === p.leaderboard_score) + 1 }));
}

function matches(all = false) {
  return state.data.matches.filter(m => m.format === state.format && (all ? (!selectedWeek() || m.week <= selectedWeek()) : m.week === selectedWeek()));
}

function weekSelect() {
  return `<label class="sr-label"><span class="small">Week commencing</span><select class="week-select" data-change="week">${[...state.data.weeks].reverse().map(w => `<option value="${w.week}" ${selectedWeek() === w.week ? 'selected' : ''}>${date(w.week)} ${w.week.slice(0, 4)}</option>`).join('')}</select></label>`;
}

function head(kicker, title, description, actions = weekSelect()) {
  return `<div class="page-head"><div><div class="eyebrow">${esc(kicker)}</div><h1>${esc(title)}</h1><p>${description}</p></div><div class="page-actions">${actions}</div></div>`;
}

function panel(title, subtitle, content, actions = '', cls = '') {
  return `<section class="panel ${cls}"><div class="panel-head"><div><h2>${title}</h2>${subtitle ? `<p>${subtitle}</p>` : ''}</div>${actions}</div>${content}</section>`;
}

function empty(title, text, action = '') {
  return `<div class="empty">${icon('results', 'empty-icon')}<h2>${title}</h2><p>${text}</p>${action}</div>`;
}

function metric(label, value, foot, kind = 'overview') {
  return `<div class="metric"><div class="metric-label">${label}${icon(kind, 'metric-icon')}</div><div class="metric-value mono">${value}</div><div class="metric-foot">${foot}</div></div>`;
}

function table(headers, body, cls = '') {
  return `<div class="table-wrap"><table class="${cls}"><thead><tr>${headers.map(h => `<th>${h}</th>`).join('')}</tr></thead><tbody>${body}</tbody></table></div>`;
}

function render() {
  if (!state.data) return;
  const parts = location.hash.slice(1).split('/');
  state.route = parts[0] || 'overview';
  if (!nav.some(n => n[0] === state.route)) state.route = 'overview';

  $('#nav').innerHTML = nav.map(([r, t]) => `<a href="#${r}" class="${state.route === r ? 'active' : ''}" ${state.route === r ? 'aria-current="page"' : ''}>${icon(r)}${t}</a>`).join('');
  $('#page-name').textContent = nav.find(n => n[0] === state.route)[1];
  $$('[data-format]').forEach(b => b.classList.toggle('active', b.dataset.format === state.format));
  document.title = `${$('#page-name').textContent} · Rankington`;

  const pages = {
    overview,
    players: () => players(parts[1]),
    results,
    predictions,
    planner,
    attendance: attendancePage,
    models: modelsPage,
    admin: adminPage,
  };
  $('#main').innerHTML = pages[state.route]();
  if (state.route === 'admin' && state.key) loadDrafts();
}

function chartSVG(ids, metric = 'rating', data = state.data) {
  const weeks = data.weeks.filter(w => !selectedWeek() || w.week <= selectedWeek()).map(w => w.week);
  const W = 880, H = Math.max(315, ids.length * 18 + 68), left = 47, right = 130, top = 24, bottom = 44;
  const pw = W - left - right, ph = H - top - bottom;

  const series = ids.map(id => {
    const history = data.ratings.filter(r => r.player_id === id && r.format === state.format && weeks.includes(r.week));
    const p = data.players.find(p => p.id === id);
    const points = [];
    if (metric === 'rating') {
      const first = history[0] ? weeks.indexOf(history[0].week) : weeks.length;
      points.push([first, 1000]);
    }
    for (const r of history) {
      const y = metric === 'rating' ? r.end_rating : metric === 'competition' ? r.leaderboard_score : metric === 'wins' ? r.win_percentage : r.total_wins - r.total_expected_wins;
      if (y != null) points.push([weeks.indexOf(r.week) + 1, y]);
    }
    return { id, p, points };
  }).filter(s => s.points.length);

  if (!series.length) return empty('No games in this format yet', 'Play and publish a session to start the chart.');

  const values = series.flatMap(s => s.points.map(p => p[1]));
  let lo = Math.min(...values), hi = Math.max(...values);
  if (metric === 'wins') {
    lo = 0;
    hi = 100;
  } else {
    const pad = Math.max(metric === 'xwins' ? 1 : 20, (hi - lo) * .18);
    lo -= pad;
    hi += pad;
  }

  const x = n => left + n / Math.max(1, weeks.length) * pw;
  const y = n => top + (hi - n) / (hi - lo) * ph;

  let svg = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(metric)} trend by week"><title>${esc(metric)} trend by week. Exact values are available in the table below.</title>`;
  for (let i = 0; i < 5; i++) {
    const v = lo + (hi - lo) * i / 4;
    svg += `<line class="gridline" x1="${left}" y1="${y(v)}" x2="${W - right + 5}" y2="${y(v)}"/><text x="${left - 12}" y="${y(v) + 4}" text-anchor="end">${fmt(v, metric === 'xwins' ? 1 : 0)}${metric === 'wins' ? '%' : ''}</text>`;
  }

  const ticks = [0, ...weeks.map((_, i) => i + 1)];
  const step = Math.max(1, Math.ceil(weeks.length / 8));
  for (const i of ticks) {
    if (i % step && i !== weeks.length) continue;
    svg += `<text x="${x(i)}" y="${H - 15}" text-anchor="middle">${i ? date(weeks[i - 1]) : 'Start'}</text>`;
  }

  for (const s of series) {
    svg += `<path d="${s.points.map(([a, b], i) => `${i ? 'L' : 'M'}${x(a).toFixed(1)},${y(b).toFixed(1)}`).join(' ')}" fill="none" stroke="${color(s.id)}" stroke-width="2.4"/>`;
    for (const [a, b] of s.points) {
      svg += `<circle cx="${x(a)}" cy="${y(b)}" r="3" fill="${color(s.id)}"><title>${esc(s.p.name)} · ${a ? weeks[a - 1] : 'Start'} · ${fmt(b, 1)}</title></circle>`;
    }
  }

  const labels = series.map(s => ({ ...s, desired: y(s.points.at(-1)[1]) })).sort((a, b) => a.desired - b.desired);
  const gap = Math.min(19, ph / Math.max(1, labels.length - 1));
  labels.forEach((s, i) => s.ly = Math.max(s.desired, i ? labels[i - 1].ly + gap : top));
  if (labels.at(-1)?.ly > top + ph) {
    labels.at(-1).ly = top + ph;
    for (let i = labels.length - 2; i >= 0; i--) labels[i].ly = Math.min(labels[i].ly, labels[i + 1].ly - gap);
  }

  for (const s of labels) {
    const [a, b] = s.points.at(-1);
    svg += `<path d="M${x(a) + 5},${y(b)} L${W - right + 14},${s.ly}" stroke="${color(s.id)}" stroke-width="1" fill="none" opacity=".6"/><text class="end-label" x="${W - right + 20}" y="${s.ly + 4}">${esc(s.p.name)}</text>`;
  }
  return svg + '</svg>';
}

function chartPanel(ids = board().map(p => p.player_id)) {
  state.chartIds = ids;
  return panel(
    'The season so far',
    '',
    `<div class="chart-toolbar"><div class="legend">${ids.map(id => `<button data-action="toggle-line" data-id="${id}" class="${state.hidden.has(id) ? 'off' : ''}" aria-pressed="${!state.hidden.has(id)}"><span class="dot" style="background:${color(id)}"></span>${esc(name(id))}</button>`).join('')}</div></div><div class="chart-area">${chartSVG(ids.filter(id => !state.hidden.has(id)), state.chart)}</div><div class="panel-foot"><span>${state.chart === 'rating' ? 'Skill Elo excludes attendance deductions.' : state.chart === 'wins' ? 'Cumulative wins divided by cumulative games.' : state.chart === 'xwins' ? 'Actual wins minus expected wins, accumulated.' : 'Skill Elo minus attendance deductions.'}</span><div class="inline">${btn('SVG', 'export-chart', 'small quiet')}${btn('Elo PNG', 'download-chart', 'small quiet')}</div></div>`,
    `<select data-change="chart" aria-label="Chart metric">${[['rating', 'Skill Elo'], ['competition', 'Leaderboard score'], ['wins', 'Win percentage'], ['xwins', 'Wins above expected']].map(([v, t]) => `<option value="${v}" ${state.chart === v ? 'selected' : ''}>${t}</option>`).join('')}</select>`
  );
}

function leaderboard() {
  const list = board();
  return panel(
    'Club standings',
    `Competition score · ${esc(state.format)}`,
    table(
      ['#', 'Player', 'Score', 'Elo', 'Week', 'W / L'],
      list.map((p, i) => `<tr><td class="rank">${p.rank}</td><td><a class="person" href="#players/${p.player_id}">${avatar(p)}<span>${esc(p.name)}<span class="sub">${p.provisional ? 'Provisional · ' : ''}${p.total_games} games${p.attendance_penalty ? ' · −' + p.attendance_penalty + ' attendance' : ''}</span></span></a></td><td class="mono"><strong>${fmt(p.leaderboard_score, 1)}</strong></td><td class="muted mono">${fmt(p.end_rating, 1)}</td><td class="${p.delta >= 0 ? 'positive' : 'negative'} mono">${signed(p.delta)}</td><td class="mono">${p.total_wins} / ${p.total_losses}</td></tr>`).join('')
    ) + `<div class="panel-foot"><span>Elo − attendance = competition score</span><a href="#attendance">Attendance policy</a></div>`
  );
}

function resultRow(m, clickable = true) {
  const upset = m.expected_team1 != null && ((m.expected_team1 < .5 && m.actual_team1) || (m.expected_team1 > .5 && !m.actual_team1));
  return `<div class="result-row"><div class="${m.score1 > m.score2 ? '' : 'muted'}">${esc((m.team1_names || m.team1.map(name)).join(' + '))}<div class="result-meta">${date(m.week)}${upset ? ' · Upset' : ''}</div></div><${clickable ? 'button' : 'div'} ${clickable ? `class="table-link score" data-action="match-detail" data-id="${esc(m.match_id)}"` : 'class="score"'}>${m.team1_score ?? m.score1} <span>:</span> ${m.team2_score ?? m.score2}</${clickable ? 'button' : 'div'}><div class="team-right ${m.score2 > m.score1 ? '' : 'muted'}">${esc((m.team2_names || m.team2.map(name)).join(' + '))}<div class="result-meta">${m.expected_team1 == null ? 'Draft' : `${fmt(100 * m.expected_team1, 0)}% / ${fmt(100 * (1 - m.expected_team1), 0)}% expected`}</div></div></div>`;
}

function overview() {
  const b = board(), leader = b.find(p => p.total_games > 0), ms = matches(), active = b.filter(p => p.games);
  const riser = [...active].sort((a, b) => b.delta - a.delta)[0];
  const upsets = ms.filter(m => (m.expected_team1 < .5 && m.actual_team1) || (m.expected_team1 > .5 && !m.actual_team1));

  return head('', 'Overview Page', `A general view of the standings, as of ${selectedWeek() ? `Week of ${date(selectedWeek())}, ${selectedWeek().slice(0, 4)}.` : 'the selected week.'}`)
    + `<div class="metrics">${metric('Club leader', esc(leader?.name || '—'), leader ? `${fmt(leader.leaderboard_score, 1)} competition score` : 'No games in this format yet', 'players')}${metric('Biggest move', riser ? `<span class="positive">${signed(riser.delta)}</span>` : '—', riser ? `${esc(riser.name)} · skill Elo this week` : 'No games this week', 'models')}${metric('Matches played', ms.length, `${active.length} active players this week`, 'results')}${metric('Upsets', upsets.length, 'Lower-probability team won', 'predictions')}</div>`
    + chartPanel()
    + `<div class="two-col"><div>${leaderboard()}</div><div>${panel('This week’s story', 'What changed on court.', `<div class="panel-body"><div class="story"><h3>${riser ? `${esc(riser.name)} makes the biggest gain` : 'A fresh start'}</h3><p>${riser ? `${riser.wins} wins from ${riser.games} games, against ${fmt(riser.expected_wins, 1)} expected wins. Skill rating ${signed(riser.delta)}.` : 'Publish a week to see the story behind the scores.'}</p></div><div class="story"><h3>${upsets.length ? 'The odds were there to be beaten' : 'Looking beyond the score'}</h3><p>${upsets.length ? `${upsets.length} of ${ms.length} matches went to the less-favoured team. Open the probability grid to see the individual results.` : 'Expected wins account for the strength of both teammates and opponents.'}</div>`)}${panel('Recent results', date(selectedWeek()), `<div class="panel-body">${ms.slice(-3).reverse().map(m => resultRow(m)).join('') || '<p>No results yet.</p>'}</div>`, `<a class="small" href="#results">View all</a>`)}</div></div>`;
}

function players(pid) {
  const b = board();
  if (!pid) {
    return head('', 'Player Page', 'Track all information for a certain player.')
      + `<div class="card-grid">${b.map((p, i) => `<a class="player-card" href="#players/${p.player_id}"><div class="inline spread"><div class="person">${avatar(p)}<span>${esc(p.name)}<span class="sub">#${p.rank} · ${p.provisional ? 'Provisional' : 'Established'} · ${state.format}</span></span></div>${badge(p.attendance_penalty ? `−${p.attendance_penalty} attendance` : 'Active', p.attendance_penalty ? 'orange' : 'green')}</div><div class="player-stats"><div><strong>${fmt(p.end_rating, 1)}</strong><span>SKILL ELO</span></div><div><strong>${pct(p.win_percentage)}</strong><span>WIN RATE</span></div><div><strong>${p.total_games}</strong><span>GAMES</span></div></div></a>`).join('')}</div>`;
  }

  const p = b.find(p => p.player_id === pid) || rows().find(p => p.player_id === pid);
  if (!p) return empty('Player not available', 'Choose a player who had joined by the selected week.', '<a class="button" href="#players">All players</a>');

  const ms = matches(true).filter(m => [...m.team1, ...m.team2].includes(pid));
  const partner = new Map(), opponent = new Map();
  for (const m of ms) {
    const side = m.team1.includes(pid), a = side ? m.team1 : m.team2, b = side ? m.team2 : m.team1;
    const win = side ? m.actual_team1 : 1 - m.actual_team1, e = side ? m.expected_team1 : 1 - m.expected_team1;
    for (const [ids, map] of [[a.filter(x => x !== pid), partner], [b, opponent]]) {
      for (const id of ids) {
        const item = map.get(id) || { id, games: 0, wins: 0, ew: 0 };
        item.games++;
        item.wins += win;
        item.ew += e;
        map.set(id, item);
      }
    }
  }

  const history = state.data.ratings.filter(r => r.player_id === pid && r.format === state.format && r.week <= selectedWeek());
  const relations = (map, title) => panel(title, '', table(['Player', 'Games', 'W / L', 'xWins'], [...map.values()].sort((a, b) => b.games - a.games).map(r => `<tr><td>${esc(name(r.id))}</td><td>${r.games}</td><td>${r.wins} / ${r.games - r.wins}</td><td>${fmt(r.ew, 1)}</td></tr>`).join('') || '<tr><td colspan="4">No records yet.</td></tr>'));

  return head('', p.name, `Skill / form / partnerships: ${state.format}`, `<a class="button quiet" href="#players">All players</a>${weekSelect()}`)
    + `<div class="metrics">${metric('Skill Elo', fmt(p.end_rating, 1), `${signed(p.delta)} this week`)}${metric('Competition score', fmt(p.leaderboard_score, 1), `${p.attendance_penalty} attendance deduction`)}${metric('Win percentage', pct(p.win_percentage), `${p.total_wins} wins / ${p.total_games} games`)}${metric('Wins above expected', signed(p.total_wins - p.total_expected_wins), `${fmt(p.total_expected_wins, 1)} expected wins`)}</div>`
    + chartPanel([pid])
    + `<div class="equal-col">${relations(partner, 'Partnerships')}${relations(opponent, 'Opponents')}</div>`
    + panel('Week by week', 'Expected wins use ratings from the start of each week.', table(['Week', 'Games', 'Wins', 'xWins', 'Difference', 'Elo', 'Penalty'], history.map(r => `<tr><td>${date(r.week)}</td><td>${r.games}</td><td>${r.wins}</td><td>${fmt(r.expected_wins, 2)}</td><td class="${r.wins >= r.expected_wins ? 'positive' : 'negative'}">${signed(r.wins - r.expected_wins, 2)}</td><td>${fmt(r.end_rating, 1)}</td><td>${r.attendance_penalty}</td></tr>`).join('')));
}

function results() {
  const b = board(), ms = matches();
  return head('', 'Results & insights.', 'Do a deeper dive into scores.', `${btn('Export CSV', 'export-csv', 'quiet')}${weekSelect()}`)
    + panel('Expected wins vs actual wins', 'Each player’s xWins is the sum of their team’s pre-week win probabilities.', table(['Player', 'Games', 'Wins', 'Losses', 'xWins', 'Above expected', 'Elo change'], b.filter(p => p.games).sort((a, b) => (b.wins - b.expected_wins) - (a.wins - a.expected_wins)).map(p => `<tr><td><a href="#players/${p.player_id}">${esc(p.name)}</a></td><td>${p.games}</td><td>${p.wins}</td><td>${p.losses}</td><td>${fmt(p.expected_wins, 2)}</td><td class="${p.wins >= p.expected_wins ? 'positive' : 'negative'}">${signed(p.wins - p.expected_wins, 2)}</td><td class="${p.delta >= 0 ? 'positive' : 'negative'}">${signed(p.delta)}</td></tr>`).join('')))
    + panel('Match log', `${ms.length} games · click a score to inspect the calculation`, `<div class="panel-body"><label>Filter by player<input id="match-search" placeholder="Type a name…" type="search"></label><div id="match-list">${ms.map(m => `<div data-match-names="${esc([...m.team1_names, ...m.team2_names].join(' ').toLowerCase())}">${resultRow(m)}</div>`).join('') || empty('No matches this week', 'Try another week or switch playing format.')}</div></div>`);
}

function matchDetail(id) {
  const m = state.data.matches.find(m => m.match_id === id);
  if (!m) return;
  modal('Inside the result', `${resultRow(m, false)}<div class="metrics" style="grid-template-columns:1fr 1fr;margin-top:20px">${metric('Team 1 expectation', pct(m.expected_team1 * 100), `${fmt(m.team1_rating, 1)} average Elo`)}${metric('Team 2 expectation', pct((1 - m.expected_team1) * 100), `${fmt(m.team2_rating, 1)} average Elo`)}</div><p>Every teammate receives the same change. Opponents receive its negative.</p><div class="code">Base change = K × (${m.actual_team1} − ${fmt(m.expected_team1, 4)}) = ${signed(m.raw_delta_per_team1_player, 3)}<br>Margin multiplier = ${fmt(m.margin_multiplier, 3)}<br>Change per Team 1 player = ${signed(m.delta_per_team1_player, 3)}</div><p class="section-note">${esc(m.prediction_origin)} · ${esc(m.model_id)}. Attendance is applied separately after all games in the week.</p>`);
}

function attendancePage() {
  const week = selectedWeek(), records = state.data.attendance.filter(r => r.week === week), w = state.data.weeks.find(w => w.week === week);
  return head('', 'Attendance Page', 'Adjusting for when people miss games.')
    + panel('Attendance ledger', `${date(week)} · ${w?.attendance_counts ? 'Attendance counts this week' : 'Exempt from attendance increases'}`, table(['Player', 'Games', 'Attendance', 'Missed weeks', 'Deduction', 'This week'], records.filter(r => !state.data.players.find(p => p.id === r.player_id)?.archived).map(r => `<tr><td>${esc(r.name)}</td><td>${r.games}</td><td>${badge(r.qualified ? (r.credit_reason ? 'Admin credit' : 'Qualified') : r.counts ? 'Did not qualify' : 'Exempt', r.qualified ? 'green' : r.counts ? 'orange' : '')}</td><td>${r.missed_weeks}</td><td>${r.penalty} points</td><td class="${r.change > 0 ? 'negative' : r.change < 0 ? 'positive' : 'muted'}">${r.change > 0 ? '−' : r.change < 0 ? '+' : ''}${Math.abs(r.change)} score</td></tr>`).join('')), state.key && week ? btn(w?.attendance_counts ? 'Make week exempt' : 'Make week count', 'attendance-correction', 'quiet') : '')
    + `<div class="equal-col">${panel('What attendance means', 'The policy is visible and separate.', `<div class="panel-body"><p><strong>Competition score = skill Elo − attendance deduction.</strong></p><p>Missing a session does not claim that someone lost badminton skill, but rather affects their standing / uncertainty in a future model. If a week only has one or two games, admininstrator credit should be added.</p></div>`)}${panel('A simple example', 'Starting at zero deduction.', table(['Week', 'Participation', 'Deduction'], [['1', 'Absent', '0'], ['2', 'Absent', '15'], ['3', 'Absent', '30'], ['4', 'Returns · 3 games', '20'], ['5', 'Plays · 3 games', '10'], ['6', 'Plays · 3 games', '0']].map(r => `<tr>${r.map(c => `<td>${c}</td>`).join('')}</tr>`).join('')))}</div>`;
}

function modelsPage() {
  const current = state.data.model, models = state.models.models;
  return head('', 'Models and Histories Page', 'For modifying the rules of the engine.', badge('Uncertainty not enabled'))
    + panel('Current rating model', `${esc(current.name)} · ${esc(current.model_id)}`, `<div class="panel-body"><div class="metrics">${metric('Starting Elo', '1,000', 'Separate ratings for each format')}${metric('K factor', current.parameters.k, 'Sensitivity per match')}${metric('Elo scale', current.parameters.scale, 'Probability curve width')}${metric('Margin strength', current.parameters.margin_strength, '0 disables the score-margin bonus')}</div><div class="code">Team rating = mean of teammate Elo<br>P(Team 1 wins) = 1 / (1 + 10^((Team 2 − Team 1) / scale))<br>Margin = 1 + strength × min(9, max(0, |score difference| − 2)) / 9<br>Per-player change = K × (result − probability) × margin</div></div>`)
    + `<div class="equal-col">${panel('Model versions', 'To be worked on, currently admin only.', `<div class="panel-body stack">${models.map(m => `<div class="inline spread"><div><strong>${esc(m.name)}</strong><p class="small" style="margin:6px 0 0">K ${m.parameters.k} · scale ${m.parameters.scale} · margin ${m.parameters.margin_strength}</p></div>${state.key ? btn('Preview', 'preview-model', 'small', `data-id="${m.model_id}"`) : badge(m.model_id === state.models.current_model ? 'Published' : 'Candidate')}</div>`).join('<div class="divider" style="margin:4px 0"></div>')}${state.key ? `<details><summary>Create model version</summary><form id="model-form" class="stack" style="margin-top:16px"><label>Name<input name="name" required maxlength="100" placeholder="Lower sensitivity trial"></label><div class="form-grid three"><label>K<input name="k" type="number" value="24" min="1" max="128" step="1" required></label><label>Scale<input name="scale" type="number" value="400" min="100" max="1200" required></label><label>Margin strength<input name="margin_strength" type="number" value="1" min="0" max="2" step=".1" required></label></div><button class="button primary">Save candidate</button></form></details>` : '<p class="section-note">Administrator access is required to create or activate a model.</p>'}</div>`)}${panel('Published run archive', 'To be worked on, currently admin only.', `<div class="panel-body"><label>Rating run<select data-change="run"><option value="">Current published run</option>${state.runs.runs.map(r => `<option value="${r.id}" ${r.id === state.runId ? 'selected' : ''}>${esc(r.created_at)} · ${esc(r.kind)} · ${r.id.slice(0, 6)}</option>`).join('')}</select></label></div></div>`)}</div>`;
}

function roster(prefix, ids = null) {
  const active = state.data.players.filter(p => !p.archived);
  return `<div class="roster">${active.map(p => `<label><input type="checkbox" name="${prefix}" value="${p.id}" ${(ids ? ids.includes(p.id) : true) ? 'checked' : ''}>${esc(p.name)}</label>`).join('')}</div>`;
}

const chosen = (form, key) => $$(`input[name="${key}"]:checked`, form).map(e => e.value);

function predictions() {
  return head('', 'Odds Table', 'Compare valid team combinations, both tested and not.', badge('Based on skill Elo', 'orange'))
    + panel('Build your grid', 'Select 4-12 players for doubles, or 2-12 for singles.', `<form id="grid-form" class="panel-body"><div class="form-grid"><div class="full">${roster('grid-player')}</div><label><span>Prediction basis</span><select name="week"><option value="">Next session · current published ratings</option>${[...state.data.weeks].reverse().map(w => `<option value="${w.week}">${date(w.week)} · opening ratings + results</option>`).join('')}</select></label><div class="inline" style="align-self:end"><button class="button primary">Generate grid</button></div></div></form>`)
    + `<div id="grid-output">${empty('Explore a matchup', 'Choose the players and generate a grid. Shared-player combinations are excluded.')}</div>`;
}

function heat(p) {
  const a = [77, 75, 129], b = [237, 140, 79];
  return `rgb(${a.map((x, i) => Math.round(x + (b[i] - x) * p)).join(',')})`;
}

function gridHTML(g) {
  const lookup = new Map();
  for (const c of g.cells) {
    lookup.set(`${c.row},${c.col}`, { ...c, p: c.probability });
    lookup.set(`${c.col},${c.row}`, { ...c, p: 1 - c.probability });
  }
  const label = t => t.names.join(' + ');
  return panel('Chance the row team wins', `${esc(g.basis)} · ${g.cells.length} valid games · ${esc(g.model.name)}`, `<div class="panel-body"><div class="grid-legend"><span>Less likely</span><span class="heat-ramp"></span><span>More likely</span><span>● Played</span><span>◆ Includes an upset</span></div></div><div class="table-wrap"><table class="grid-table"><thead><tr><th>Row vs column</th>${g.teams.map(t => `<th scope="col"><span>${esc(label(t))}</span></th>`).join('')}</tr></thead><tbody>${g.teams.map((a, i) => `<tr><th scope="row">${esc(label(a))}</th>${g.teams.map((b, j) => { const c = lookup.get(`${i},${j}`); if (!c) return '<td class="overlap" title="Teams share a player">—</td>'; return `<td style="background:${heat(c.p)}"><button data-action="grid-cell" data-row="${i}" data-col="${j}" aria-label="${esc(label(a))} versus ${esc(label(b))}: ${fmt(c.p * 100, 0)} percent. ${c.results.length} recorded games.">${fmt(c.p * 100, 0)}%${c.results.length ? `<span class="played-dot">${c.results.some(r => r.upset) ? '◆' : '●'}</span>` : ''}</button></td>`; }).join('')}</tr>`).join('')}</tbody></table></div><div class="panel-foot"><span>Click a cell for each recorded game.</span></div>`)
    + `<details><summary>Accessible matchup list</summary>${table(['Team 1', 'Team 2', 'Team 1 chance', 'Recorded games'], g.cells.map(c => `<tr><td>${esc(label(g.teams[c.row]))}</td><td>${esc(label(g.teams[c.col]))}</td><td>${pct(c.probability * 100)}</td><td>${c.results.length}</td></tr>`).join(''))}</details>`;
}

function gridDetail(i, j) {
  const g = state.grid, c = g.cells.find(c => c.row === Math.min(i, j) && c.col === Math.max(i, j));
  if (!c) return;
  const reverse = i > j, p = reverse ? 1 - c.probability : c.probability;
  modal('Matchup details', `<h3>${esc(g.teams[i].names.join(' + '))} <span class="muted">vs</span> ${esc(g.teams[j].names.join(' + '))}</h3><div class="metrics" style="grid-template-columns:1fr 1fr">${metric('Row team', pct(p * 100), `${fmt(g.teams[i].rating, 1)} mean Elo`)}${metric('Column team', pct((1 - p) * 100), `${fmt(g.teams[j].rating, 1)} mean Elo`)}</div>${c.results.length ? table(['Match', 'Score · row first', 'Outcome', 'Winner’s chance'], c.results.map(r => `<tr><td>${esc(r.match_id)}</td><td>${reverse ? r.score2 : r.score1} - ${reverse ? r.score1 : r.score2}</td><td>${badge(r.upset ? 'Upset' : Math.abs(p - .5) < 1e-12 ? 'Even matchup' : 'Favoured result', r.upset ? 'orange' : '')}</td><td>${pct(r.winner_probability * 100)}</td></tr>`).join('')) : 'No recorded games for this matchup in the selected view.'}`);
}

function planner() {
  return head('', 'Session Page', 'Generate schedules for playing matches.', btn('Print schedule', 'print', 'quiet'))
    + panel('Who’s playing?', 'Select the attendees and choose how to build the session.', `<form id="schedule-form" class="panel-body"><div class="form-grid three"><div class="full">${roster('schedule-player')}</div><label>Mode<select name="mode"><option value="balanced">Balanced teams</option><option value="matchmaking">Similar skill groups</option><option value="round-robin">Round robin / partner rotation</option></select></label><label>Courts<input name="courts" type="number" value="1" min="1" max="12" required></label><label>Rounds<input name="rounds" type="number" value="9" min="1" max="30" required></label><label>Seed<input name="seed" type="number" value="0" step="1" required></label><div class="full form-actions"><button class="button primary">Generate session</button><span class="small">${state.format === 'doubles' ? '4' : '2'} players per court · attendance deductions excluded</span></div></div></form>`)
    + `<div id="schedule-output">${state.schedule && state.schedule.format === state.format ? scheduleHTML(state.schedule) : empty('A fair start for everyone', 'Your schedule will include each match, court assignment, rest rounds and game counts.')}</div>`;
}

function scheduleHTML(s, saved = false) {
  return `<div class="callout">${esc(s.note)}</div><div class="metrics">${metric('Court rounds', s.rounds.length, `${s.courts} court${s.courts === 1 ? '' : 's'}`, 'planner')}${metric('Games', s.rounds.reduce((n, r) => n + r.matches.length, 0), `${Object.keys(s.games_per_player).length} players`, 'results')}${metric('Games per player', `${Math.min(...Object.values(s.games_per_player))}-${Math.max(...Object.values(s.games_per_player))}`, 'Rest rounds are listed below', 'players')}${metric(s.partner_coverage ? 'Partner coverage' : 'Pair coverage', s.partner_coverage ? `${s.partner_coverage.covered}/${s.partner_coverage.possible}` : s.opponent_counts.length, s.partner_coverage ? 'Unique partnerships scheduled' : 'Unique opponent pairs', 'overview')}</div>${panel('Game time', 'Use the counts to decide whether to add another round.', `<div class="panel-body tag-list">${Object.entries(s.games_per_player).map(([p, n]) => badge(`${s.names[p]} · ${n} games`)).join('')}</div>`, !saved ? `<div class="inline">${btn('CSV template', 'schedule-csv', 'small quiet')}${state.key ? btn('Save to draft session', 'save-schedule', 'small primary') : ''}</div>` : '')}<div class="rounds">${s.rounds.map(r => `<section class="round"><header><h3>Round ${r.round}</h3>${badge(`${r.matches.length} court${r.matches.length > 1 ? 's' : ''}`)}</header>${r.matches.map(m => `<div class="result-row"><div>${esc(m.team1_names.join(' + '))}<div class="result-meta">Court ${m.court} · ${fmt(m.expected_team1 * 100, 0)}%</div></div><div class="muted small">vs</div><div class="team-right">${esc(m.team2_names.join(' + '))}<div class="result-meta">${fmt((1 - m.expected_team1) * 100, 0)}%</div></div></div>${saved ? btn(state.draft.matches.some(x => x.match_id === m.match_id) ? 'Edit result' : 'Enter result', 'fixture-result', 'small quiet', `data-id="${m.match_id}"`) : ''}`).join('')}<div class="round-foot">Resting: ${esc(r.bye_names.join(', ') || 'Nobody')}</div></section>`).join('')}</div><p class="section-note">Generated ${esc(s.generated_at.replace('T', ' ').slice(0, 16))} UTC · ${esc(s.model_id)}.</p>`;
}

function adminPage() {
  if (!state.key) {
    return head('', 'Administrator Page', 'Enter weeks and scores.', '')
      + `<section class="panel">${empty('Administrator access required', 'Unlock access with your API key to manage.', btn('Unlock access', 'login', 'primary'))}</section>`;
  }
  return head('', 'Run the club.', 'Drafts stay private until you publish.', `<div class="inline">${btn('Database backup', 'backup', 'quiet')}${btn('Audit log', 'audit', 'quiet')}</div>`)
    + `<div class="equal-col">${panel('Weekly drafts', 'Combine every session before you update one week.', `<div class="panel-body"><div id="draft-list"><p>Loading drafts…</p></div><form id="create-week-form" class="form-grid" style="margin-top:20px"><label>Week commencing Monday<input type="date" name="week" required value="${nextMondayValue()}"></label><label class="check" style="align-self:end"><input type="checkbox" name="counts" checked>Count attendance</label><div class="full"><button class="button primary">Create draft week</button></div></form></div>`)}${panel('Player management', 'Register players before adding scores.', `<div class="panel-body"><form id="add-player-form" class="inline"><label style="flex:1">Player name<input name="name" required maxlength="100" placeholder="Full name or nickname"></label><button class="button" style="align-self:end">Add player</button></form><div class="divider"></div><div class="inline"><label style="flex:1">Edit player<select id="edit-player-select">${state.data.players.map(p => `<option value="${p.id}">${esc(p.name)}${p.archived ? ' (archived)' : ''}</option>`).join('')}</select></label>${btn('Edit', 'edit-player', 'quiet', 'style="align-self:end"')}</div></div>`)}</div>`
    + `<div id="draft-editor">${state.draft ? draftHTML() : ''}</div>`
    + panel('Correct a published week', 'Upload a corrected CSV for a week. Later weeks will be calculated.', `<form id="correction-form" class="panel-body form-grid"><label>Published week<select name="week" required>${[...state.data.weeks].reverse().map(w => `<option value="${w.week}">${w.week}</option>`).join('')}</select></label><label>Complete replacement CSV<input type="file" name="file" accept=".csv,text/csv" required></label><div class="full"><button class="button quiet">Preview correction</button></div></form>`)
    + `<p class="section-note">Use the backup button before upgrades.</p>`;
}

function nextMondayValue() {
  const d = new Date(), day = d.getUTCDay();
  d.setUTCDate(d.getUTCDate() - ((day + 6) % 7));
  return d.toISOString().slice(0, 10);
}

async function loadDrafts() {
  try {
    const drafts = await api('/drafts', { auth: true });
    const el = $('#draft-list');
    if (el) {
      el.innerHTML = drafts.length
        ? drafts.map(w => `<div class="inline spread" style="margin-bottom:10px"><span>${esc(w.week)} ${badge(w.status === 'cancelled' ? 'Cancelled' : 'Draft')}</span>${w.status === 'cancelled' ? btn('Reopen', 'reopen-week', 'small', `data-week="${w.week}" data-revision="${w.revision}"`) : btn('Open week', 'open-draft', 'small', `data-week="${w.week}"`)}</div>`).join('')
        : '<p class="small">No unpublished weeks. Create one when you’re ready.</p>';
    }
  } catch (e) {
    showError(e);
  }
}

async function openDraft(week) {
  state.draft = await api('/drafts/' + week, { auth: true });
  state.weekPreview = null;
  state.editMatch = null;
  if (state.route !== 'admin') {
    location.hash = 'admin';
  } else {
    $('#draft-editor').innerHTML = draftHTML();
    $('#draft-editor').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
}

function options(selected, emptyLabel = 'Select player') {
  return `<option value="">${emptyLabel}</option>` + state.data.players.filter(p => !p.archived && p.joined_after_week < state.draft.week).map(p => `<option value="${p.id}" ${p.id === selected ? 'selected' : ''}>${esc(p.name)}</option>`).join('');
}

function draftHTML() {
  const d = state.draft;
  if (!d) return '';
  return panel(`Week of ${date(d.week)}`, 'Private draft · changes take effect only after publication.', `<div class="panel-body"><div class="inline spread"><div class="tag-list">${badge(`${d.matches.length} matches`)}${badge(`${d.sessions.length} sessions`)}${badge(d.attendance_counts ? 'Attendance counts' : 'Attendance exempt', d.attendance_counts ? '' : 'orange')}</div><div class="inline">${btn('Cancel week', 'cancel-week', 'quiet')}${btn('Preview & publish week', 'preview-week', 'primary')}</div></div><div class="divider"></div><form id="week-policy-form" class="inline spread"><label class="check"><input type="checkbox" name="counts" ${d.attendance_counts ? 'checked' : ''}>This week counts towards missed-week deductions</label><button class="button small quiet">Save attendance setting</button></form><details><summary>Attendance credits (${d.credits.length})</summary><p class="section-note">Use a credit when someone attended but could not complete three games, giving an audit reason.</p>${d.credits.map(c => `<div class="inline spread" style="margin-bottom:10px"><span class="small">${esc(name(c.player_id))} · ${esc(c.reason)}</span>${btn('Remove', 'remove-credit', 'small quiet', `data-id="${c.player_id}"`)}</div>`).join('')}<form id="credit-form" class="form-grid"><label>Player<select name="player_id" required>${options('')}</select></label><label>Reason<input name="reason" required maxlength="500" placeholder="Attended, but injured after game 2"></label><div><button class="button small">Add credit</button></div></form></details><details><summary>Sessions & saved fixtures (${d.sessions.length})</summary><div class="stack" style="margin-top:16px">${d.sessions.map(s => `<div class="inline spread"><div><strong>${esc(s.title)}</strong><p class="small" style="margin:5px 0">${esc(s.date)} · ${s.attendance.length} intended attendees</p></div>${s.schedule.rounds ? btn('Open fixtures', 'session-fixtures', 'small', `data-id="${s.id}"`) : badge('No schedule saved')}</div>`).join('')}</div><form id="session-form" class="form-grid" style="margin-top:22px"><label>Title<input name="title" required value="Club session" maxlength="100"></label><label>Date<input type="date" name="date" required value="${d.week}" min="${d.week}"></label><div class="full"><p class="small">Intended attendees (attendance credit still depends on completed games)</p>${roster('session-player')}</div><div class="full"><button class="button">Add session</button></div></form></details><div class="divider"></div><h3 id="score-heading">${state.editMatch ? 'Edit result' : 'Enter a result'}</h3><div id="score-form-container">${scoreForm()}</div><details><summary>Import scores from CSV</summary><p class="section-note">For singles use Format=singles, Player1 vs Player2, and leave Player3/Player4 blank.</p><div class="code">MatchID,Player1,Player2,Player3,Player4,Team1Score,Team2Score,Format</div><form id="draft-csv-form" class="form-actions"><input type="file" name="file" accept=".csv,text/csv" required><button class="button">Add CSV to draft</button></form></details><div class="divider"></div><h3>Saved results</h3>${table(['Match', 'Team 1', 'Score', 'Team 2', 'Format', 'Actions'], d.matches.map(m => `<tr><td class="small">${esc(m.match_id.slice(0, 18))}</td><td>${esc(m.team1.map(name).join(' + '))}</td><td>${m.score1} - ${m.score2}</td><td>${esc(m.team2.map(name).join(' + '))}</td><td>${m.format}</td><td><div class="inline">${btn('Edit', 'edit-match', 'small quiet', `data-id="${esc(m.match_id)}"`)}${btn('Delete', 'delete-match', 'small danger', `data-id="${esc(m.match_id)}"`)}</div></td></tr>`).join('') || '<tr><td colspan="6">No scores saved yet.</td></tr>')}</div>`);
}

function scoreForm() {
  const m = state.editMatch, fmt = m?.format || state.format, n = fmt === 'doubles' ? 2 : 1;
  return `<form id="score-form" class="form-grid"><input type="hidden" name="match_id" value="${esc(m?.match_id || crypto.randomUUID())}"><label>Format<select name="format" data-change="score-format"><option value="doubles" ${fmt === 'doubles' ? 'selected' : ''}>Doubles</option><option value="singles" ${fmt === 'singles' ? 'selected' : ''}>Singles</option></select></label><label>Session<select name="session_id"><option value="">Unassigned</option>${state.draft.sessions.map(s => `<option value="${s.id}" ${s.id === m?.session_id ? 'selected' : ''}>${esc(s.title)} · ${esc(s.date)}</option>`).join('')}</select></label><div class="stack"><span class="small">TEAM 1</span>${Array.from({ length: n }, (_, i) => `<label>Player ${i + 1}<select name="team1" required>${options(m?.team1?.[i])}</select></label>`).join('')}<label>Points<input name="team1_score" type="number" min="0" max="2147483647" value="${m?.score1 ?? ''}" required></label></div><div class="stack"><span class="small">TEAM 2</span>${Array.from({ length: n }, (_, i) => `<label>Player ${i + 1}<select name="team2" required>${options(m?.team2?.[i])}</select></label>`).join('')}<label>Points<input name="team2_score" type="number" min="0" max="2147483647" value="${m?.score2 ?? ''}" required></label></div><div class="form-actions full"><button class="button primary">${m ? 'Save changes' : 'Save result'}</button>${m ? btn('Cancel edit', 'cancel-edit', 'quiet') : ''}<span class="small">First to 11, win by two. Draft only.</span></div></form>`;
}

async function reloadDraft() {
  state.draft = await api('/drafts/' + state.draft.week, { auth: true });
  state.weekPreview = null;
  state.editMatch = null;
  const el = $('#draft-editor');
  if (el) el.innerHTML = draftHTML();
}

async function previewWeek() {
  const d = state.draft, p = await api(`/drafts/${d.week}/preview`, { auth: true });
  state.weekPreview = p;
  modal('Review the complete week', `<p>${d.matches.length} matches across ${d.sessions.length || 'unassigned'} sessions. Publishing applies the weekly update once to all results.</p>${table(['Player', 'Format', 'Games', 'Elo change', 'New Elo', 'Deduction', 'Score'], p.ratings.filter(r => r.week === d.week && (r.games || r.attendance_penalty)).map(r => `<tr><td>${esc(r.name)}</td><td>${r.format}</td><td>${r.games}</td><td class="${r.delta >= 0 ? 'positive' : 'negative'}">${signed(r.delta)}</td><td>${fmt(r.end_rating, 1)}</td><td>${r.attendance_penalty}</td><td>${fmt(r.leaderboard_score, 1)}</td></tr>`).join(''))}<div class="callout" style="margin-top:20px">${d.attendance_counts ? 'Attendance deductions and recovery are included.' : 'This week is exempt from new attendance deductions.'} Check that both sessions have been entered before publishing.</div><div class="form-actions">${btn('Publish this week', 'publish-week', 'primary')}${btn('Keep editing', 'close-dialog', 'quiet')}</div>`);
}

async function previewModel(id) {
  const p = await api('/ratings/recalculate', { method: 'POST', auth: true, body: { preview: true, model_id: id } });
  state.modelPreview = p;
  const last = state.data.weeks.at(-1)?.week || '';
  const changes = p.changes.filter(c => c.week === last);
  modal('Model replay preview', `<p>${esc(p.model.name)}. Historical weeks are replayed in order using their opening ratings.</p>${table(['Player', 'Format', 'Current Elo', 'Candidate Elo', 'Difference'], changes.map(c => `<tr><td>${esc(c.name)}</td><td>${c.format}</td><td>${fmt(c.before, 1)}</td><td>${fmt(c.after, 1)}</td><td>${signed(c.after - c.before)}</td></tr>`).join(''))}${table(['Format', 'Matches', 'Current Brier', 'Candidate Brier', '50/50 baseline'], ['doubles', 'singles'].map(f => { const a = p.baseline_evaluation.formats[f], b = p.evaluation.formats[f]; return `<tr><td>${f}</td><td>${b.matches}</td><td>${a.brier == null ? '—' : fmt(a.brier, 4)}</td><td>${b.brier == null ? '—' : fmt(b.brier, 4)}</td><td>0.2500</td></tr>`; }).join(''))}<p class="section-note">Lower Brier is better. ${esc(p.evaluation.basis)} Publishing creates a new run; earlier runs remain accessible.</p><div class="form-actions">${btn('Publish model version', 'publish-model', 'primary')}${btn('Keep current model', 'close-dialog', 'quiet')}</div>`);
}

const actions = {
  'close-dialog': closeModal,
  login,
  logout() {
    state.key = '';
    state.actor = '';
    state.draft = null;
    updateAdmin();
    closeModal();
    render();
  },
  'toggle-line'(b) {
    const id = b.dataset.id;
    state.hidden.has(id) ? state.hidden.delete(id) : state.hidden.add(id);
    render();
  },
  'match-detail': b => matchDetail(b.dataset.id),
  'grid-cell': b => gridDetail(Number(b.dataset.row), Number(b.dataset.col)),
  async 'download-chart'() {
    const ids = (state.chartIds || board().map(p => p.player_id)).filter(id => !state.hidden.has(id));
    if (!ids.length || ids.length > 24) throw new Error('Select 1-24 players for the PNG export.');
    const q = new URLSearchParams({ format: state.format });
    for (const id of ids) q.append('player_ids', id);
    if (state.runId) q.set('run_id', state.runId);
    if (selectedWeek()) q.set('week', selectedWeek());
    download(await api('/charts/ratings.png?' + q, { blob: true }), `rankington-${state.format}-elo.png`);
  },
  'export-chart'() {
    const svg = $('.chart');
    if (!svg) throw new Error('No chart to export.');
    const clone = svg.cloneNode(true);
    clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
    clone.insertAdjacentHTML('afterbegin', '<style>text{font:12px sans-serif;fill:#b0bbc8}.end-label{fill:#eef1f4}.gridline{stroke:#343c47;stroke-dasharray:3 5}</style><rect width="100%" height="100%" fill="#1d2229"/>');
    download(new Blob([new XMLSerializer().serializeToString(clone)], { type: 'image/svg+xml' }), `rankington-${state.format}-${state.chart}.svg`);
  },
  async 'export-csv'() {
    const q = new URLSearchParams({ format: state.format });
    if (selectedWeek()) q.set('week', selectedWeek());
    download(await api('/export/matches.csv?' + q, { blob: true }), `rankington-${selectedWeek()}-${state.format}.csv`);
  },
  print() {
    window.print();
  },
  'schedule-csv'() {
    const s = state.schedule;
    if (!s) throw new Error('Generate a schedule first.');
    const safe = v => `"${String(v ?? '').replace(/"/g, '""')}"`;
    const lines = [['MatchID', 'Player1', 'Player2', 'Player3', 'Player4', 'Team1Score', 'Team2Score', 'Format']];
    for (const r of s.rounds) {
      for (const m of r.matches) {
        const ns = [...m.team1_names, ...m.team2_names];
        ns.push(...Array(4 - ns.length).fill(''));
        lines.push([m.match_id, ...ns, '', '', s.format]);
      }
    }
    download(new Blob([lines.map(r => r.map(safe).join(',')).join('\r\n')], { type: 'text/csv' }), `rankington-${s.format}-schedule.csv`);
  },
  async 'save-schedule'() {
    if (!state.schedule) throw new Error('Generate a schedule first.');
    const drafts = (await api('/drafts', { auth: true })).filter(d => d.status === 'draft');
    if (!drafts.length) {
      modal('Create a draft first', '<p>Create a weekly draft and a session in Administration, then return here to save this schedule.</p><a href="#admin" class="button primary" data-action="close-dialog">Open administration</a>');
      return;
    }
    const details = await Promise.all(drafts.map(d => api('/drafts/' + d.week, { auth: true })));
    state.saveTargets = details;
    const sessions = details.flatMap(d => d.sessions.map(s => ({ ...s, revision: d.revision })));
    modal('Save to a draft session', sessions.length ? `<form id="save-schedule-form"><label>Session<select name="session">${sessions.map(s => `<option value="${s.id}">${s.week} · ${esc(s.title)}</option>`).join('')}</select></label><p class="section-note">This replaces any saved fixture list for that session. Existing scored matches are retained.</p><div class="form-actions"><button class="button primary">Save fixture list</button></div></form>` : '<p>Add a session inside your draft week first.</p><a class="button" href="#admin" data-action="close-dialog">Open administration</a>');
  },
  'open-draft': b => openDraft(b.dataset.week),
  'cancel-edit'() {
    state.editMatch = null;
    $('#score-form-container').innerHTML = scoreForm();
    $('#score-heading').textContent = 'Enter a result';
  },
  'edit-match'(b) {
    state.editMatch = state.draft.matches.find(m => m.match_id === b.dataset.id);
    $('#score-form-container').innerHTML = scoreForm();
    $('#score-heading').textContent = 'Edit result';
    $('#score-heading').scrollIntoView({ behavior: 'smooth' });
  },
  'delete-match'(b) {
    modal('Delete this draft result?', `<p>The result will be removed from the draft. Published ratings have not used it.</p><div class="form-actions">${btn('Delete result', 'confirm-delete', 'danger', `data-id="${esc(b.dataset.id)}"`)}${btn('Keep result', 'close-dialog', 'quiet')}</div>`);
  },
  async 'confirm-delete'(b) {
    await api(`/drafts/${state.draft.week}/matches/${encodeURIComponent(b.dataset.id)}?revision=${state.draft.revision}`, { method: 'DELETE', auth: true });
    closeModal();
    await reloadDraft();
    toast('Draft result deleted.');
  },
  async 'remove-credit'(b) {
    await api('/drafts/' + state.draft.week, {
      method: 'PATCH',
      auth: true,
      body: {
        revision: state.draft.revision,
        credits: state.draft.credits.filter(c => c.player_id !== b.dataset.id).map(({ player_id, reason }) => ({ player_id, reason })),
      },
    });
    await reloadDraft();
  },
  'session-fixtures'(b) {
    const s = state.draft.sessions.find(s => s.id === b.dataset.id);
    state.fixtureSession = s.id;
    modal(s.title, scheduleHTML(s.schedule, true));
  },
  'fixture-result'(b) {
    const session = state.draft.sessions.find(s => s.id === state.fixtureSession);
    const m = session.schedule.rounds.flatMap(r => r.matches).find(m => m.match_id === b.dataset.id);
    state.editMatch = state.draft.matches.find(x => x.match_id === m.match_id) || { ...m, session_id: session.id };
    closeModal();
    $('#score-form-container').innerHTML = scoreForm();
    $('#score-heading').textContent = 'Record scheduled result';
    $('#score-heading').scrollIntoView({ behavior: 'smooth' });
  },
  'preview-week': previewWeek,
  'cancel-week'() {
    modal('Cancel this draft week?', `<p>The draft and its results will be retained privately. It will not affect ratings or attendance. You can reopen it before publishing a later week.</p><div class="form-actions">${btn('Cancel the week', 'confirm-cancel-week', 'danger')}${btn('Keep editing', 'close-dialog', 'quiet')}</div>`);
  },
  async 'confirm-cancel-week'() {
    await api(`/drafts/${state.draft.week}/cancel`, { method: 'POST', auth: true, body: { revision: state.draft.revision } });
    state.draft = null;
    closeModal();
    render();
    toast('Week cancelled; private results retained.');
  },
  async 'reopen-week'(b) {
    await api(`/drafts/${b.dataset.week}/reopen`, { method: 'POST', auth: true, body: { revision: Number(b.dataset.revision) } });
    await openDraft(b.dataset.week);
    await loadDrafts();
  },
  async 'publish-week'() {
    const p = state.weekPreview;
    if (!p) throw new Error('Preview the week first.');
    await api(`/drafts/${state.draft.week}/publish`, { method: 'POST', auth: true, body: { revision: p.draft_revision, data_revision: p.data_revision } });
    state.draft = null;
    state.weekPreview = null;
    state.runId = null;
    closeModal();
    await refresh();
    toast('Week published. Ratings updated once for all matches.');
  },
  'preview-model': b => previewModel(b.dataset.id),
  async 'publish-model'() {
    const p = state.modelPreview;
    if (!p) throw new Error('Preview the model first.');
    await api('/ratings/recalculate', { method: 'POST', auth: true, body: { preview: false, model_id: p.model.model_id, expected_revision: p.data_revision } });
    state.runId = null;
    closeModal();
    await refresh();
    toast('Model published. Previous run is preserved in the archive.');
  },
  async 'attendance-correction'() {
    const w = state.data.weeks.find(w => w.week === selectedWeek()), counts = !w.attendance_counts;
    const p = await api(`/weeks/${w.week}/attendance`, { method: 'POST', auth: true, body: { attendance_counts: counts, preview: true } });
    state.attendancePreview = { ...p, week: w.week, counts };
    const old = new Map(state.data.attendance.map(r => [r.week + r.player_id, r.penalty]));
    const changed = p.attendance.filter(r => old.get(r.week + r.player_id) !== r.penalty);
    modal('Review attendance change', `<p>${esc(w.week)} will ${counts ? 'count towards' : 'be exempt from'} attendance increases. Skill Elo does not change.</p>${changed.length ? table(['Week', 'Player', 'Old deduction', 'New deduction'], changed.map(r => `<tr><td>${r.week}</td><td>${esc(r.name)}</td><td>${old.get(r.week + r.player_id) || 0}</td><td>${r.penalty}</td></tr>`).join('')) : '<p>No attendance deductions change.</p>'}<div class="form-actions">${btn('Apply attendance change', 'publish-attendance', 'primary')}${btn('Cancel', 'close-dialog', 'quiet')}</div>`);
  },
  async 'publish-attendance'() {
    const p = state.attendancePreview;
    await api(`/weeks/${p.week}/attendance`, { method: 'POST', auth: true, body: { attendance_counts: p.counts, preview: false, expected_revision: p.data_revision } });
    state.runId = null;
    closeModal();
    await refresh();
    toast('Attendance policy updated for that week.');
  },
  'edit-player'() {
    const p = state.data.players.find(p => p.id === $('#edit-player-select').value);
    if (!p) return;
    modal('Edit player', `<form id="edit-player-form" class="stack"><input type="hidden" name="id" value="${p.id}"><label>Name<input name="name" required maxlength="100" value="${esc(p.name)}"></label><label>Aliases (comma separated)<input name="aliases" value="${esc(p.aliases.join(', '))}" placeholder="Nicknames used in CSV uploads"></label><label class="check"><input type="checkbox" name="archived" ${p.archived ? 'checked' : ''}>Archive player from the current roster</label><p class="section-note"> the player from planning and the active leaderboard.</p><button class="button primary">Save player</button></form>`);
  },
  async backup() {
    download(await api('/admin/backup', { auth: true, blob: true }), `rankington-backup-${new Date().toISOString().slice(0, 10)}.sqlite3`);
    toast('SQLite backup downloaded.');
  },
  async audit() {
    const entries = await api('/admin/audit', { auth: true });
    modal('Administrator audit log', table(['Time (UTC)', 'Administrator', 'Action'], entries.map(e => `<tr><td>${esc(e.created_at)}</td><td>${esc(e.actor)}</td><td><details style="border:0;padding:0"><summary>${esc(e.action)}</summary><pre class="code">${esc(JSON.stringify(e.payload, null, 2))}</pre></details></td></tr>`).join('')));
  },
  async 'publish-correction'() {
    const p = state.correction;
    if (!p) throw new Error('Preview correction first.');
    const body = new FormData();
    body.set('file', p.file);
    await api(`/weeks/${p.week}/import?preview=false&expected_revision=${p.revision}`, { method: 'PUT', auth: true, body });
    state.runId = null;
    closeModal();
    await refresh();
    toast('Correction published. Later weeks have been recalculated.');
  },
};

const forms = {
  async 'login-form'(form) {
    const key = new FormData(form).get('key').trim();
    state.key = key;
    try {
      const r = await api('/auth/check', { auth: true });
      state.actor = r.actor;
    } catch (e) {
      state.key = '';
      throw e;
    }
    updateAdmin();
    closeModal();
    render();
    toast('Administrator access unlocked for this tab.');
  },
  async 'grid-form'(form) {
    const data = new FormData(form), q = new URLSearchParams({ format: state.format });
    for (const id of chosen(form, 'grid-player')) q.append('player_ids', id);
    if (data.get('week')) q.set('week', data.get('week'));
    if (state.runId) q.set('run_id', state.runId);
    const g = await api('/predictions?' + q);
    state.grid = g;
    if ($('#grid-output')) $('#grid-output').innerHTML = gridHTML(g);
  },
  async 'schedule-form'(form) {
    const data = new FormData(form);
    const settings = {
      player_ids: chosen(form, 'schedule-player'),
      mode: data.get('mode'),
      rounds: Number(data.get('rounds')),
      seed: Number(data.get('seed')),
      courts: Number(data.get('courts')),
      format: state.format,
    };
    state.schedule = await api('/schedule', { method: 'POST', body: settings });
    state.scheduleSettings = settings;
    if ($('#schedule-output')) $('#schedule-output').innerHTML = scheduleHTML(state.schedule);
  },
  async 'save-schedule-form'(form) {
    const sid = new FormData(form).get('session'), d = state.saveTargets.find(d => d.sessions.some(s => s.id === sid));
    await api(`/drafts/${d.week}/sessions/${sid}/schedule`, { method: 'POST', auth: true, body: { revision: d.revision, settings: state.scheduleSettings } });
    closeModal();
    toast('Fixture list saved to the draft session.');
  },
  async 'create-week-form'(form) {
    const data = new FormData(form);
    const d = await api('/drafts', { method: 'POST', auth: true, body: { week: data.get('week'), attendance_counts: data.has('counts') } });
    await openDraft(d.week);
    await loadDrafts();
    toast('Draft week created.');
  },
  async 'add-player-form'(form) {
    const data = new FormData(form);
    await api('/players', { method: 'POST', auth: true, body: { name: data.get('name') } });
    await refresh();
    toast('Player registered at 1000 in each format.');
  },
  async 'edit-player-form'(form) {
    const data = new FormData(form);
    await api('/players/' + data.get('id'), {
      method: 'PATCH',
      auth: true,
      body: {
        name: data.get('name'),
        aliases: data.get('aliases').split(',').map(s => s.trim()).filter(Boolean),
        archived: data.has('archived'),
      },
    });
    closeModal();
    state.runId = null;
    await refresh();
  },
  async 'week-policy-form'(form) {
    await api('/drafts/' + state.draft.week, { method: 'PATCH', auth: true, body: { revision: state.draft.revision, attendance_counts: new FormData(form).has('counts') } });
    await reloadDraft();
    toast('Attendance setting saved.');
  },
  async 'credit-form'(form) {
    const data = new FormData(form);
    const credits = state.draft.credits.filter(c => c.player_id !== data.get('player_id')).map(({ player_id, reason }) => ({ player_id, reason }));
    credits.push({ player_id: data.get('player_id'), reason: data.get('reason') });
    await api('/drafts/' + state.draft.week, { method: 'PATCH', auth: true, body: { revision: state.draft.revision, credits } });
    await reloadDraft();
    toast('Attendance credit recorded.');
  },
  async 'session-form'(form) {
    const data = new FormData(form);
    await api(`/drafts/${state.draft.week}/sessions`, { method: 'POST', auth: true, body: { revision: state.draft.revision, title: data.get('title'), date: data.get('date'), attendance: chosen(form, 'session-player') } });
    await reloadDraft();
    toast('Session added.');
  },
  async 'score-form'(form) {
    const data = new FormData(form);
    const body = {
      revision: state.draft.revision,
      match_id: data.get('match_id'),
      format: data.get('format'),
      session_id: data.get('session_id') || null,
      team1: data.getAll('team1'),
      team2: data.getAll('team2'),
      team1_score: Number(data.get('team1_score')),
      team2_score: Number(data.get('team2_score')),
    };
    await api(`/drafts/${state.draft.week}/matches`, { method: 'POST', auth: true, body });
    await reloadDraft();
    toast('Result saved to the private draft.');
  },
  async 'draft-csv-form'(form) {
    const body = new FormData();
    body.set('file', new FormData(form).get('file'));
    const r = await api(`/drafts/${state.draft.week}/import?revision=${state.draft.revision}`, { method: 'POST', auth: true, body });
    await reloadDraft();
    toast(`${r.added} new results added to the draft.`);
  },
  async 'model-form'(form) {
    const data = new FormData(form);
    await api('/models', { method: 'POST', auth: true, body: { name: data.get('name'), parameters: { k: Number(data.get('k')), scale: Number(data.get('scale')), margin_strength: Number(data.get('margin_strength')) } } });
    await refresh();
    toast('Candidate saved. Preview before publishing it.');
  },
  async 'correction-form'(form) {
    const data = new FormData(form), body = new FormData();
    body.set('file', data.get('file'));
    const p = await api(`/weeks/${data.get('week')}/import?preview=true`, { method: 'PUT', auth: true, body });
    if (p.status === 'already_imported') {
      toast('These matches already match the published week.');
      return;
    }
    state.correction = { week: data.get('week'), file: data.get('file'), revision: p.data_revision };
    const old = new Map(state.data.ratings.map(r => [r.week + r.format + r.player_id, r.end_rating]));
    modal('Review score correction', `<p>Replacing all ${p.matches} matches for ${p.week}. These weeks will be recalculated: ${p.recalculated_weeks.map(esc).join(', ')}.</p>${table(['Week', 'Player', 'Format', 'Current Elo', 'New Elo'], p.ratings.filter(r => Math.abs(r.end_rating - (old.get(r.week + r.format + r.player_id) ?? 1000)) > 1e-9).map(r => `<tr><td>${r.week}</td><td>${esc(r.name)}</td><td>${r.format}</td><td>${fmt(old.get(r.week + r.format + r.player_id) ?? 1000, 1)}</td><td>${fmt(r.end_rating, 1)}</td></tr>`).join(''))}<div class="form-actions">${btn('Publish correction', 'publish-correction', 'primary')}${btn('Cancel', 'close-dialog', 'quiet')}</div>`);
  },
};

document.addEventListener('click', async event => {
  const b = event.target.closest('[data-action]');
  if (!b || !actions[b.dataset.action] || b.disabled) return;
  try {
    b.disabled = true;
    await actions[b.dataset.action](b);
  } catch (e) {
    showError(e);
  } finally {
    b.disabled = false;
  }
});

document.addEventListener('submit', async event => {
  const form = event.target;
  if (!forms[form.id]) return;
  event.preventDefault();
  const button = $('button[type="submit"],button:not([type]):not([data-action])', form);
  try {
    if (button) button.disabled = true;
    await forms[form.id](form);
  } catch (e) {
    showError(e);
  } finally {
    if (button) button.disabled = false;
  }
});

document.addEventListener('change', async event => {
  const el = event.target;
  try {
    switch (el.dataset.change) {
      case 'week':
        state.week = el.value;
        render();
        break;
      case 'chart':
        state.chart = el.value;
        render();
        break;
      case 'run':
        state.runId = el.value || null;
        await refresh();
        break;
      case 'score-format':
        state.editMatch = { ...(state.editMatch || {}), format: el.value, team1: [], team2: [], match_id: state.editMatch?.match_id || crypto.randomUUID() };
        $('#score-form-container').innerHTML = scoreForm();
        break;
    }
  } catch (e) {
    showError(e);
  }
});

document.addEventListener('input', event => {
  if (event.target.id === 'match-search') {
    const text = event.target.value.toLowerCase();
    $$('[data-match-names]').forEach(e => e.hidden = !e.dataset.matchNames.includes(text));
  }
});

$$('[data-format]').forEach(b => b.addEventListener('click', () => {
  state.format = b.dataset.format;
  state.hidden.clear();
  render();
}));

$('#admin-button').addEventListener('click', login);
$('#menu').addEventListener('click', () => $('#sidebar').classList.toggle('open'));

window.addEventListener('hashchange', () => {
  $('#sidebar').classList.remove('open');
  render();
  window.scrollTo(0, 0);
});

$('#dialog').addEventListener('click', e => {
  if (e.target === $('#dialog')) {
    const r = $('#dialog').getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) closeModal();
  }
});

refresh().catch(error => {
  $('#api-status').textContent = 'API unavailable';
  $('#status-dot').className = 'bad';
  $('#main').innerHTML = head('Connection needed', 'API is down.', 'The website loaded, but it could not retrieve published data.', '')
    + `<div class="callout error">${esc(error.message)}</div>`
    + `<section class="panel">${empty('Check the API service', `Expected API: ${esc(API)}. This website needs Rankington API v2. Check FastAPI, the Cloudflare Tunnel route and CORS, then reload.`, '<button class="button primary" id="retry">Try again</button>')}</section>`;
  $('#retry').addEventListener('click', () => location.reload());
});