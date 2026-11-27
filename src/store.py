# src > store.py // @toblobs // 27.11.26
# for (rankington)

import json
import math
import sqlite3
from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path

from .__init__ import *

from .core import DomainError, name_key, valid_score, validate_week, expected, natural_key, ensure_format
from .models import DEFAULT, ENGINE, attendance, calculate, validate_model
from .editing import Editing
from .importing import Importing

class Store(Editing, Importing):
    
    def __init__(self, path = 'data/badminton.sqlite3'):
        
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents = True, exist_ok = True)
        
        with sqlite3.connect(self.path) as db:
            
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript((Path(__file__).parent / 'schema.sql').read_text())
            
        with self.connection(True) as db:
            
            initialized = self.meta(db, 'initialized')
            if initialized not in (None, '2'): raise DomainError('Unsupported database version; use the matching application release')
            
            if not initialized: 
                
                db.execute('INSERT OR IGNORE INTO Models(id,name,engine,parameters) VALUES(?,?,?,?)', (DEFAULT['model_id'], DEFAULT['name'], ENGINE, dumps(DEFAULT['parameters'])))
                
                self.set_meta(db, 'current_model', DEFAULT['model_id'])
                self.set_meta(db, 'data_revision', 0)
                
                self._migrate(db)
                
                self.set_meta(db, 'initialized', '2')
                self._publish_run(db, 'migration')

    @contextmanager
    def connection(self, write = False):
        
        db = sqlite3.connect(self.path, timeout = 10)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        
        try:
            
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db
            db.commit()
            
        except BaseException:
            db.rollback()
            raise
        
        finally: db.close()

    @staticmethod
    def meta(db, key, default = None):
        
        row = db.execute('SELECT value FROM Meta WHERE key=?', (key,)).fetchone()
        return row[0] if row else default

    @staticmethod
    def set_meta(db, key, value):
        
        db.execute('INSERT OR REPLACE INTO Meta VALUES(?,?)', (key, str(value)))

    def bump(self, db):
        
        value = int(self.meta(db, 'data_revision', 0)) + 1 # type: ignore
        self.set_meta(db, 'data_revision', value)
        return value

    @staticmethod
    def audit(db, actor, action, payload): db.execute('INSERT INTO Audit(actor,action,payload) VALUES(?,?,?)', (actor, action, dumps(payload)))

    def _migrate(self, db):
        
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        
        if 'Players' not in tables: return
        old = {t: [dict(r) for r in db.execute('SELECT * FROM ' + t)] for t in ['Players', 'Weeks', 'Matches', 'Ratings', 'MatchCalculations'] if t in tables}
        
        db.execute('INSERT INTO LegacySnapshot(payload) VALUES(?)', (dumps(old),))
        
        for p in old['Players']:
            db.execute('INSERT INTO Players(id,name,name_key,joined_after_week) VALUES(?,?,?,?)', (p['player_id'], p['name'], p['name_key'], p['joined_after_week']))
        
        for w in old.get('Weeks', []):
            db.execute("INSERT INTO Weeks(week,status,attendance_counts,legacy_k) VALUES(?,'published',0,?)", (w['week'], w['k']))
            db.execute('INSERT INTO Sessions(id,week,title,date) VALUES(?,?,?,?)', ('legacy-' + w['week'], w['week'], 'Imported session', w['week']))
        
        for i, m in enumerate(sorted(old.get('Matches', []), key = lambda m: (m['week'], natural_key(m['match_id'])))):
            db.execute('INSERT INTO Matches(id,week,session_id,format,team1,team2,score1,score2,sequence) VALUES(?,?,?,?,?,?,?,?,?)', (m['match_id'], m['week'], 'legacy-' + m['week'], 'doubles', dumps([m['player1'], m['player2']]), dumps([m['player3'], m['player4']]), m['team1_score'], m['team2_score'], i))

    @staticmethod
    def _players(db): return [dict(r, player_id = r['id'], aliases = json.loads(r['aliases'])) for r in db.execute('SELECT * FROM Players ORDER BY name_key')]

    def players(self): 
        with self.connection() as db: return self._players(db)

    def _model(self, db, model_id = None):
        
        model_id = model_id or self.meta(db, 'current_model')
        
        r = db.execute('SELECT * FROM Models WHERE id=?', (model_id,)).fetchone()
        if not r: raise DomainError('Model not found', 404)
        
        return dict(r, model_id = r['id'], parameters = json.loads(r['parameters']), uncertainty = False)

    def models(self):
        
        with self.connection() as db: return {'current_model': self.meta(db, 'current_model'), 'models': [self._model(db, r[0]) for r in db.execute('SELECT id FROM Models ORDER BY created_at,id')], 'attendance_ATTENDANCE_POLICY': ATTENDANCE_POLICY}

    def add_model(self, body, actor = 'admin'):
        
        params = validate_model(body)
        name = body.get('name', '').strip()
        
        if not 1 <= len(name) <= 100: raise DomainError('Model name must have 1-100 characters')
        mid = uid()
        
        with self.connection(True) as db:
            
            db.execute('INSERT INTO Models(id,name,engine,parameters) VALUES(?,?,?,?)', (mid, name, ENGINE, dumps(params)))
            self.audit(db, actor, 'create_model', {'model_id': mid, 'parameters': params})
            return self._model(db, mid)

    @staticmethod
    def _matches(db, week = None):
        rows = db.execute('SELECT * FROM Matches' + (' WHERE week=?' if week else '') + ' ORDER BY week,sequence,id', (week,) if week else ())
        return [dict(r, match_id = r['id'], team1 = json.loads(r['team1']), team2 = json.loads(r['team2']), team1_score = r['score1'], team2_score = r['score2']) for r in rows]

    def _compute(self, db, model_id = None, include_draft = None):
        
        model = self._model(db, model_id)
        
        players = self._players(db)
        names = {p['id']: p['name'] for p in players}
        
        weeks = [dict(w) for w in db.execute("SELECT * FROM Weeks WHERE status='published' OR week=? ORDER BY week", (include_draft,))]
        
        ratings = {f: defaultdict(lambda: START_ELO) for f in FORMATS}
        totals = {f: defaultdict(lambda: [0, 0, 0, 0, 0.0]) for f in FORMATS}
        penalties, missed = defaultdict(int), defaultdict(int)
        
        output, calculations, attendance_rows = [], [], []
        
        for w in weeks:
            
            week = w['week']
            eligible = [p for p in players if p['joined_after_week'] < week]
            matches = self._matches(db, week)
            games = Counter(p for m in matches for p in m['team1'] + m['team2'])
            credits = {r['player_id']: r['reason'] for r in db.execute('SELECT * FROM Credits WHERE week=?', (week,))}
            
            for p in eligible:
                
                pid = p['id']
                qualified = games[pid] >= ATTENDANCE_POLICY['minimum_games'] or pid in credits # type: ignore
                before = penalties[pid]
                penalties[pid], missed[pid] = attendance(before, missed[pid], qualified, bool(w['attendance_counts']))
                attendance_rows.append({'week': week, 'player_id': pid, 'name': p['name'], 'games': games[pid], 'qualified': qualified, 'credit_reason': credits.get(pid), 'counts': bool(w['attendance_counts']), 'missed_weeks': missed[pid], 'penalty': penalties[pid], 'change': penalties[pid] - before})
            
            for fmt in FORMATS:
                
                opening = {p['id']: ratings[fmt][p['id']] for p in eligible}
                changes = defaultdict(list)
                stats = defaultdict(lambda: [0, 0, 0, 0, 0.0])
                
                for m in matches:
                    
                    if m['format'] != fmt: continue
                    k = w['legacy_k'] if model['model_id'] == DEFAULT['model_id'] else None
                    c = calculate([opening[p] for p in m['team1']], [opening[p] for p in m['team2']], m['score1'], m['score2'], model['parameters'], k)
                    
                    calculated = dict(m, **c, team1_names = [names[p] for p in m['team1']], team2_names = [names[p] for p in m['team2']], model_id = model['model_id'], prediction_origin = 'replayed from week-opening ratings')
                    if fmt == 'doubles': calculated.update({f'player{i + 1}': p for i, p in enumerate(m['team1'] + m['team2'])})
                    calculations.append(calculated)
                    
                    for team, sign in [(m['team1'], 1), (m['team2'], -1)]:
                        
                        won = c['actual_team1'] if sign == 1 else 1 - c['actual_team1']
                        pf, pa = (m['score1'], m['score2']) if sign == 1 else (m['score2'], m['score1'])
                        ew = c['expected_team1'] if sign == 1 else 1 - c['expected_team1']
                        
                        for pid in team:
                            changes[pid].append(sign * c['delta_per_team1_player'])
                            for j, value in enumerate([1, won, pf, pa, ew]): stats[pid][j] += value
                
                for p in eligible:
                    
                    pid = p['id']; delta = math.fsum(changes[pid]); end = opening[pid] + delta
                    
                    ratings[fmt][pid] = end
                    for j, value in enumerate(stats[pid]): totals[fmt][pid][j] += value
                    
                    g, wins, pf, pa, ew = stats[pid]; tg, tw, tpf, tpa, tew = totals[fmt][pid]
                    
                    output.append(dict(week = week, format = fmt, player_id = pid, name = p['name'], start_rating = opening[pid], end_rating = end, delta = delta,
                                       games = g, wins = wins, losses = g - wins, points_for = pf, points_against = pa, expected_wins = ew,
                                       total_games = tg, total_wins = tw, total_losses = tg - tw, total_points_for = tpf, total_points_against = tpa, total_expected_wins = tew,
                                       win_percentage = 100 * tw / tg if tg else None, attendance_penalty = penalties[pid], leaderboard_score = end - penalties[pid], provisional = tg < 20, archived = bool(p['archived']), uncertainty = None))
        
        return dict(model = model, attendance_ATTENDANCE_POLICY = ATTENDANCE_POLICY, players = players, weeks = weeks, ratings = output, matches = calculations, attendance = attendance_rows, data_revision = int(self.meta(db, 'data_revision', 0)))

    def _publish_run(self, db, kind):
        
        payload = self._compute(db)
        rid = uid()
        
        db.execute('INSERT INTO Runs(id,model_id,source_revision,kind,payload) VALUES(?,?,?,?,?)', (rid, payload['model']['model_id'], payload['data_revision'], kind, dumps(payload)))
        self.set_meta(db, 'current_run', rid)
        
        return rid

    def snapshot(self, run_id = None):
        
        with self.connection() as db:
            
            r = db.execute('SELECT * FROM Runs WHERE id=?', (run_id or self.meta(db, 'current_run'),)).fetchone()
            if not r: raise DomainError('Rating run not found', 404)
            
            payload = json.loads(r['payload'])
            
            for row in payload['attendance']: 
                if row.get('credit_reason'): row['credit_reason'] = 'Administrator credit'
            
            return dict(payload, run_id = r['id'], created_at = r['created_at'])

    def weeks(self): return self.snapshot()['weeks']

    @staticmethod
    def board_from(data, format = 'doubles', week = None, sort = 'competition'):
        
        ensure_format(format)
        
        available = [w['week'] for w in data['weeks']]
        if week and week not in available: raise DomainError('Published week not found', 404)
        historical = week is not None
        week = week or (available[-1] if available else None)
        
        board = {r['player_id']: dict(r) for r in data['ratings'] if r['format'] == format and r['week'] == week}
        
        for p in data['players']:
            
            if p['id'] in board or (historical and week and p['joined_after_week'] >= week): continue
            board[p['id']] = dict(player_id = p['id'], name = p['name'], end_rating = 1000, start_rating = 1000, delta = 0, attendance_penalty = 0, leaderboard_score = 1000, games = 0, wins = 0, losses = 0, expected_wins = 0, total_games = 0, total_wins = 0, total_losses = 0, total_expected_wins = 0, win_percentage = None, provisional = True, archived = bool(p['archived']))
        
        key = 'end_rating' if sort == 'skill' else 'leaderboard_score'
        rows = sorted(board.values(), key = lambda p: (-p[key], p['name'].casefold()))
        previous = None
        
        for i, r in enumerate(rows, 1):
            rank = None
            if r[key] != previous: rank = i
            if rank: r['rank'] = rank
            previous = r[key]
        
        return rows

    def leaderboard(self, week = None, format = 'doubles', sort = 'competition', run_id = None):
        return self.board_from(self.snapshot(run_id), format, week, sort)

    def history(self, player_id, format = 'doubles', run_id = None):
        
        ensure_format(format); data = self.snapshot(run_id)
        
        p = next((p for p in data['players'] if p['id'] == player_id), None)
        if not p: raise DomainError('Player not found', 404)
        
        return dict(player = p, initial_rating = 1000, format = format, history = [r for r in data['ratings'] if r['player_id'] == player_id and r['format'] == format])

    def matches(self, week = None, limit = 100, offset = 0, format = None, player_id = None, run_id = None):
        
        if format: ensure_format(format)
        
        rows = [m for m in self.snapshot(run_id)['matches'] if (not week or m['week'] == week) and (not format or m['format'] == format) and (not player_id or player_id in m['team1'] + m['team2'])]
        return rows[offset:offset + limit]

    def insights(self, week, format = 'doubles', run_id = None):
        
        data = self.snapshot(run_id); board = self.board_from(data, format, week)
        previous = [w['week'] for w in data['weeks'] if w['week'] < week]
        old = {p['player_id']: p['rank'] for p in self.board_from(data, format, previous[-1])} if previous else {}
        
        for r in board: r.update(previous_rank = old.get(r['player_id']), rank_change = old.get(r['player_id'], r['rank']) - r['rank'])
        
        matches = [m for m in data['matches'] if m['week'] == week and m['format'] == format]
        
        pairs = defaultdict(lambda: dict(games = 0, wins = 0, expected_wins = 0)); opponents = Counter()
        
        for m in matches:
            
            for team, actual, e in [(m['team1'], m['actual_team1'], m['expected_team1']), (m['team2'], 1 - m['actual_team1'], 1 - m['expected_team1'])]:
                p = pairs[tuple(sorted(team))]; p['games'] += 1; p['wins'] += actual; p['expected_wins'] += e
            
            for p in m['team1']:
                for q in m['team2']: opponents[tuple(sorted((p, q)))] += 1
        
        names = {p['id']: p['name'] for p in data['players']}
        adjacency = defaultdict(set)
        
        for m in matches:
            group = m['team1'] + m['team2']
            for pid in group: adjacency[pid].update(group)
        
        seen = set(); stack = [next(iter(adjacency))] if adjacency else []
        
        while stack:
            pid = stack.pop()
            if pid not in seen: seen.add(pid); stack.extend(adjacency[pid] - seen)
       
        return dict(schedule_connected = len(seen) == len(adjacency), week = week, format = format, matches = len(matches), active_players = len({p for m in matches for p in m['team1'] + m['team2']}), rating_changes = sorted(board, key = lambda p: -p['delta']),
                    upsets = sorted([m for m in matches if (m['expected_team1'] < .5 and m['actual_team1']) or (m['expected_team1'] > .5 and not m['actual_team1'])], key = lambda m: m['expected_team1'] if m['actual_team1'] else 1 - m['expected_team1']),
                    partnerships = [dict(players = list(ids), names = [names[p] for p in ids], **v) for ids, v in pairs.items()], opponent_counts = [dict(players = list(ids), games = v) for ids, v in opponents.items()], attendance = [a for a in data['attendance'] if a['week'] == week])

    def runs(self):
        with self.connection() as db: return dict(current_run = self.meta(db, 'current_run'), runs = [dict(r) for r in db.execute('SELECT id,model_id,source_revision,kind,created_at FROM Runs ORDER BY rowid DESC LIMIT 100')])

    @staticmethod
    def evaluate(data):
        
        out = {}
        for fmt in FORMATS:
            
            rows = [m for m in data['matches'] if m['format'] == fmt]
            out[fmt] = dict(matches = len(rows), brier = math.fsum((m['expected_team1'] - m['actual_team1']) ** 2 for m in rows) / len(rows) if rows else None,
                          baseline_brier = .25, log_loss = -math.fsum(math.log(max(1e-15, m['expected_team1'] if m['actual_team1'] else 1 - m['expected_team1'])) for m in rows) / len(rows) if rows else None)
       
        return dict(formats = out, basis = 'Chronological replay (no validation).')

    def rerate(self, preview = False, model_id = None, expected_revision = None, actor = 'admin'):
        
        with self.connection(True) as db:
            
            before = json.loads(db.execute('SELECT payload FROM Runs WHERE id=?', (self.meta(db, 'current_run'),)).fetchone()[0])
            data = self._compute(db, model_id); revision = int(self.meta(db, 'data_revision', 0))
            
            if not preview and expected_revision is not None and revision != expected_revision: raise DomainError('Data changed; preview again', 409)
            
            old = {(r['week'], r['format'], r['player_id']): r for r in before['ratings']}
            changes = [dict(week = r['week'], format = r['format'], player_id = r['player_id'], name = r['name'], before = old.get((r['week'], r['format'], r['player_id']), {}).get('end_rating', 1000), after = r['end_rating']) for r in data['ratings']]
            result = dict(status = 'preview' if preview else 'published', data_revision = revision, model = data['model'], changes = changes, evaluation = self.evaluate(data), baseline_evaluation = self.evaluate(before))
            
            if not preview:
                self.set_meta(db, 'current_model', data['model']['model_id']); self.bump(db)
                result['run_id'] = self._publish_run(db, 'model-change'); self.audit(db, actor, 'publish_model', result)
            
            return result

    def backup(self, destination):
        
        destination = Path(destination)
        if destination.exists(): raise DomainError('Backup destination already exists', 409)
        destination.parent.mkdir(parents = True, exist_ok = True)
        
        with sqlite3.connect(self.path) as src, sqlite3.connect(destination) as dst: src.backup(dst)
        
        return dict(path = str(destination))
        