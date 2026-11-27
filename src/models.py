# src > models.py // @toblobs // 27.11.26
# for (rankington)

import math
from .core import DomainError

ENGINE = "average-batch-elo-v1"

DEFAULT = {"model_id": "elo-margin-v1",
           "name": "Original margin ELO",
           "engine": ENGINE,
           "parameters": {"k": 32.0, "scale": 400.0, "margin_strength": 1.0},
           "uncertainty": False}

def validate_model(model):
    
    if model.get("engine", ENGINE) != ENGINE: raise DomainError("Unsupported engine.")
    
    p = model.get("parameters", {})
    out = {}
    
    for name, default, low, high in [("k", 32, 1, 128), ("scale", 400, 100, 1200), ("margin_strength", 1, 0, 2)]:
        
        try: value = float(p.get(name, default))
        
        except (ValueError,TypeError): raise DomainError(f"Invalid {name}")
        
        if not math.isfinite(value) or not low <= value <= high: raise DomainError(f"{name} must be {low}-{high}")
    
        out[name] = value
        
    return out

def probability(a, b, params): return 1 / (1 + math.exp(max(-700, min(700, (b - a) * math.log(10) / params["scale"]))))

def calculate(team1, team2, score1, score2, params, k = None):

    a, b = sum(team1) / len(team1), sum(team2) / len(team2)
    e = probability(a, b, params)
    
    margin = 1 + params["margin_strength"] * min(9, max(0, abs(score1 - score2) - 2)) / 9
    raw = (params["k"] if k is None else k) * (int(score1 > score2) - e)
    
    return {"team1_rating": a,
            "team2_rating": b,
            "expected_team1": e,
            "actual_team1": int(score1 > score2),
            "raw_delta_per_team1_player": raw,
            "margin_multiplier": margin,
            "delta_per_team1_player": raw * margin}

def attendance(previous_penalty, missed_weeks, qualified, counts = True):

    if qualified: return max(0, previous_penalty - 10), 0
    if not counts: return previous_penalty, missed_weeks
    
    missed_weeks += 1
    return (min(30, previous_penalty + 15) if missed_weeks >= 2 else previous_penalty), missed_weeks