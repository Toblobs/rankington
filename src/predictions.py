# src > predictions.py // @toblobs // 27.11.26
# for (rankington)

from itertools import combinations
from .core import DomainError, ensure_format
from .models import probability

def grid(store, player_ids, format = 'doubles', week = None, run_id = None):
    
    ensure_format(format); n = 2 if format == 'doubles' else 1
    if not 2 * n <= len(player_ids) <= 12 or len(set(player_ids)) != len(player_ids): raise DomainError(f'Select {2 * n}-12 distinct players for the grid')
    
    data = store.snapshot(run_id); players = {p['id']: p for p in data['players']}
    
    if not set(player_ids) <= set(players): raise DomainError('Unknown player')
    
    if week:
    
        if week not in {w['week'] for w in data['weeks']}: raise DomainError('Published week not found', 404)
        rating = {r['player_id']: r['start_rating'] for r in data['ratings'] if r['week'] == week and r['format'] == format}
        if not set(player_ids) <= set(rating): raise DomainError('A selected player had not joined this week')
    
    else: rating = {p['player_id']: p['end_rating'] for p in store.board_from(data, format)}
    
    teams = [dict(ids = list(t), names = [players[p]['name'] for p in t], rating = sum(rating[p] for p in t) / n) for t in combinations(sorted(player_ids, key = lambda p: players[p]['name'].casefold()), n)]
    observed = {}
    
    if week:
    
        for m in data['matches']:
    
            if m['week'] == week and m['format'] == format:
                a, b = tuple(sorted(m['team1'])), tuple(sorted(m['team2']))
                observed.setdefault((a, b), []).append(m)
    
    cells = []
    
    for i, a in enumerate(teams):
    
        for j, b in enumerate(teams[i + 1:], i + 1):
    
            if set(a['ids']) & set(b['ids']): continue # type: ignore
            p = probability(a['rating'], b['rating'], data['model']['parameters']); outcomes = []
            ka, kb = tuple(sorted(a['ids'])), tuple(sorted(b['ids'])) # type: ignore
    
            for reverse in (False, True):
    
                for m in observed.get((kb, ka) if reverse else (ka, kb), []):
                    x, y = (m['team2_score'], m['team1_score']) if reverse else (m['team1_score'], m['team2_score'])
                    win = x > y
                    outcomes.append(dict(match_id = m['match_id'], score1 = x, score2 = y, team1_won = win, upset = (p < .5 and win) or (p > .5 and not win), winner_probability = p if win else 1 - p))
    
            cells.append(dict(row = i, col = j, probability = p, results = outcomes))
            
    return dict(format = format, week = week, run_id = data['run_id'], model = data['model'], basis = 'Week-opening replay' if week else 'Latest published skill ratings', teams = teams, cells = cells)