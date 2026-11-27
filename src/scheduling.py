# src > scheduling.py // @toblobs // 31.10.26
# for (rankington)

import itertools
import random
import uuid
import math
from collections import Counter
from functools import lru_cache
from datetime import datetime, timezone

from .core import DomainError, expected, ensure_format
from .models import probability

def schedule(store, player_ids: list, mode: str = "balanced", rounds = 7, seed = 0, format = "doubles", courts = 1) -> dict:
    
    """
    Attempts to schedule matches for a future session.
    
    Arguments
    ---------
    store : `Store`
        The Store instance.
    player_ids : `list`
        List of players to schedule. Must be between `4` and `24`, and `% 4` for `round-robin`.
    mode : `str`
        The scheduling mode:
        - `round-robin` has every player partnering every other exactly once, always with (n - 1) rounds.
        - `balanced` is a greedy heuristic favouring close team ratings and fewer repeated parnters/opponents.
        - `matchmaking` works like `balanced` but also favours players with similar individual ratings.
    rounds : `int`
        The number of rounds, must be within `1` and `12`.
    seed : `int`
        The seed for the RNG, defaults `0`.
        
    Returns
    -------
    `dict` of scheduling information.
    
    Raises
    ------
    `DomainError` if there is an issue with scheduling.
    """
    
    ensure_format(format)
    size = 4 if format == "doubles" else 2
            
    if not size <= len(player_ids) <= 24 or len(set(player_ids)) != len(player_ids): raise DomainError("Select 4-24 distinct player IDs")
    if mode not in {"balanced", "matchmaking", "round-robin"}: raise DomainError("Unknown scheduling mode")
    if not 1 <= rounds <= 30: raise DomainError("Rounds must be between 1 and 30")
    
    snapshot = store.snapshot()
    
    board = {p["player_id"]: p for p in store.board_from(snapshot, format)}
    if any(p not in board or board[p]["archived"] for p in player_ids): raise DomainError("Unknown player ID")
    
    rng = random.Random(seed) # set seed
    
    ids = sorted(player_ids)
    rng.shuffle(ids)
    
    rating = lambda t: sum(board[p]['end_rating'] for p in t) / len(t)
    params = snapshot['model']['parameters']; partners = Counter()
    
    opponents = Counter()
    games = Counter()
    last = set()
    
    output = []
    
    def cost(a, b):
    
        balance = abs(rating(a) - rating(b)) / 100
        repeats = sum(partners[tuple(sorted(t))] for t in (a, b)) if format == 'doubles' else 0
        opp = sum(opponents[tuple(sorted((p, q)))] for p in a for q in b)
        spread = (max(board[p]['end_rating'] for p in a + b) - min(board[p]['end_rating'] for p in a + b)) / 400
        
        return (repeats * 25 + opp * .3 + balance * .05 if mode == 'round-robin' else balance + repeats * .8 + opp * .1 + (spread if mode == 'matchmaking' else 0))
    
    def record(a, b, court):
        
        for t in (a, b):
            if len(t) == 2: partners[tuple(sorted(t))] += 1
            for p in t: games[p] += 1
        
        for p in a:
            for q in b: opponents[tuple(sorted((p, q)))] += 1
        
        return dict(match_id = 'fixture-' + str(uuid.uuid4()), court = court, format = format, team1 = list(a), team2 = list(b), team1_names = [board[p]['name'] for p in a], team2_names = [board[p]['name'] for p in b], team1_rating = rating(a), team2_rating = rating(b), expected_team1 = probability(rating(a), rating(b), params))
    
    if format == 'singles' and mode == 'round-robin':
        
        ring = ids + ([None] if len(ids) % 2 else [])
        fixtures = []
        
        for _ in range(len(ring) - 1):
            
            pairs = [(ring[i], ring[-i - 1]) for i in range(len(ring) // 2) if ring[i] and ring[-i - 1]]
            fixtures.extend([pairs[i:i + courts] for i in range(0, len(pairs), courts)])
            ring = [ring[0], ring[-1], *ring[1:-1]]
        
        for n in range(rounds):
            
            pairs = fixtures[n % len(fixtures)]; active = {p for pair in pairs for p in pair}
            output.append(dict(round = n + 1, matches = [record((a,), (b,), i + 1) for i, (a, b) in enumerate(pairs)], byes = [p for p in ids if p not in active]))
    
    elif format == 'doubles' and mode == 'round-robin' and len(ids) % 4 == 0:
        
        ring = ids[:]
        
        while len(output) < rounds:
        
            pairs = [(ring[i], ring[-i - 1]) for i in range(len(ring) // 2)]
        
            @lru_cache(None)
            def pair_up(remaining):
        
                if not remaining: return 0, ()
                
                a = remaining[0]
                options = []
                
                for b in remaining[1:]:
                    value, choices = pair_up(tuple(i for i in remaining if i not in (a, b)))
                    options.append((cost(pairs[a], pairs[b]) + value, ((a, b),) + choices))
                
                return min(options)
        
            _, choices = pair_up(tuple(range(len(pairs))))
            
            for offset in range(0, len(choices), courts):
            
                if len(output) >= rounds: break
            
                chunk = choices[offset:offset + courts]
                played = {p for a, b in chunk for t in (pairs[a], pairs[b]) for p in t}
            
                output.append(dict(round = len(output) + 1, matches = [record(pairs[a], pairs[b], i + 1) for i, (a, b) in enumerate(chunk)], byes = [p for p in ids if p not in played]))
            
            ring = [ring[0], ring[-1], *ring[1:-1]]
        
        needed = (len(ids) - 1) * math.ceil((len(ids) // 4) / courts)
        
    else:
        
        for number in range(rounds):
        
            priority = {p: rng.random() for p in ids}
            active = sorted(ids, key = lambda p: (games[p], p in last, priority[p]))[:courts * size]
            remaining = set(active); matches = []
        
            while remaining:
                candidates = []
                if size == 2: candidates = [((a,), (b,)) for a, b in itertools.combinations(sorted(remaining), 2)]
                
                else:
                    quartets = list(itertools.combinations(sorted(remaining), 4))
                    if len(quartets) > 500: quartets = rng.sample(quartets, 500)
                    for a, b, c, d in quartets: candidates.extend([((a, b), (c, d)), ((a, c), (b, d)), ((a, d), (b, c))])
                
                a, b = min(candidates, key = lambda t: (cost(*t), rng.random()))
                matches.append(record(a, b, len(matches) + 1)); remaining.difference_update(a + b)
            
            output.append(dict(round = number + 1, matches = matches, byes = [p for p in ids if p not in active])); last = set(active)
        
    for r in output: r['bye_names'] = [board[p]['name'] for p in r['byes']]
    
    return dict(mode = mode, format = format, seed = seed, courts = courts, rounds = output, model_id = snapshot['model']['model_id'], run_id = snapshot['run_id'], generated_at = datetime.now(timezone.utc).isoformat(),
                games_per_player = {p: games[p] for p in ids}, names = {p: board[p]['name'] for p in ids}, partner_coverage = dict(covered = len(partners), possible = len(ids) * (len(ids) - 1) // 2) if format == 'doubles' else None,
                partner_counts = [dict(players = list(p), games = n) for p, n in partners.items()], opponent_counts = [dict(players = list(p), games = n) for p, n in opponents.items()])