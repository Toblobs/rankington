# src > core.py // @toblobs // 27.11.26
# for (rankington)

import sys
import io
import json
import re
import math
import csv
import hashlib
import sqlite3
import unicodedata
import uuid
from contextlib import closing, contextmanager
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import List, Optional

from .__init__ import *

class DomainError(Exception):
    
    """
    Application exceptions.
    
    Attributes
    ----------
    message : `str`
        The exception message.
    status : `int`
        The exception HTTP status.
        
    Methods
    -------
    `__init__(self, message, status)`
        Creates the application exception.
    """
    
    def __init__(self, message: str, status: int = 422):
        
        super().__init__(message)
        self.status = status

# removal of whitespace and case problems for name lookups
def name_key(value): return unicodedata.normalize("NFC", " ".join(value.split())).casefold()

def ensure_format(value):
    if value not in FORMATS: raise DomainError('Format must be singles or doubles')
    return value
    
def expected(a: float, b: float) -> float:
    
    """
    ELO-like implementation of a win-probability formula.
    Limits `z` to interval [`-700`, `700`].
    
    Arguments
    ---------
    a : `float`
        The rating of the first team.
    b : `float`
        The rating of the second team.
    
    Returns
    -------
    `float` of the win probability for the first team.
    """
    
    z = max(-700, min(700, (b - a) * math.log(10) / 400))
    return 1 / (1 + math.exp(z)) # E = (1 / 1 + e^z)
    
def margin_multiplier(a: int, b: int) -> float:
    
    """
    Calculated the multiplier bonus based on the points difference.
    An 11-0 win gives a `2x` multiplier. A 2-point win gives a `1x` multiplier.
    Deuce (e.g. games going past 10-10) do not increase the bonus.
    
    Arguments
    ---------
    a : `float`
        The score of the first team.
    b : `float`
        The score of the second team.
    
    Returns
    -------
    `float of the multiplier bonus.
    """
    
    margin = min(9, max(0, abs(a - b) - 2)) / 9.0
    return 1.0 + margin

def valid_score(a: int, b: int) -> bool:
    
    """
    Checks if a given score for a match is valid.
    
    Arguments
    ---------
    a : `int`
        The score of the first team.
    b : `int`
        The score of the second team.
    
    Returns
    -------
    `True` if the score is valid under first-to-11 and deuce rules, else `False`.
    """
    
    hi, lo = max(a, b), min(a, b)
    bounds = ((hi == 11 and lo <= 9) or (hi >= 12 and hi - lo == 2))
    return (0 <= lo <= hi <= 2_147_483_647) and bounds

def parse_csv(text: str) -> List[dict]:
    
    """
    Takes a CSV-like string and parses it into a batch (week) of match scores.
    
    Arguments
    ---------
    text : `str`
        The string text to parse.
            
    Returns
    -------
    `List[dict]` of matches formatted {`match_id`, `names`, `scores`}.
    
    Raises
    ------
    `DomainError` if the CSV data has errors.
    """
    
    if len(text.encode("utf-8")) > 2_000_000: # length sanity check
        raise DomainError("CSV text exceeds 2MiB", 413)
    
    try:
        
        reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), strict = True)#
        
        if reader.fieldnames != CSV_HEADERS: # incorrect headers  
            raise DomainError("CSV headers must be exactly: " + ",".join(CSV_HEADERS))
        
        result, ids = [], set()
        
        for line, row in enumerate(reader, 2):
            
            if len(result) >= 10_000: # too many matches
                raise DomainError("Maximum of 10,000 matches a week")

            if None in row or any(v is None for v in row.values()): # missing a column
                raise DomainError(f"Row {line} has incorrect number of columns")
            
            match_id = row["MatchID"].strip()
            names = [row[f"Player{i}"].strip() for i in range(1, 5)] # get P1-4
    
            if not match_id or len(match_id) > 100 or match_id in ids: # bad MatchID
                raise DomainError(f"Row {line}: empty, duplicate or too-long 'MatchID'")
            
            if any(not n or len(n) > 100 for n in names) or len({name_key(n) for n in names}) != 4:
                raise DomainError(f"Row {line}: four different non-empty player names are required")
            
            try: a, b = int(row["Team1Score"]), int(row["Team2Score"]) # get team scores
            except ValueError: raise DomainError(f"Row {line}: invalid scores")
            if not valid_score(a, b): raise DomainError(f"Row {line}: invalid finishing score of {a}-{b}")

            result.append({"match_id": match_id, "names": names, "scores": [a, b]}) # add to results list
            ids.add(match_id)
            
    except csv.Error as error: # generic catch-all error
        raise DomainError(f"Invalid CSV: {error}")
    
    if not result: raise DomainError("CSV must contain at least one match")
    
    return result

def validate_week(week: str) -> str:
    
    """
    Checks if a week string is in ISO format.
    
    Arguments
    ---------
    week: `str`
        The week to check for.

    Returns
    -------
    `week`.
    
    Raises
    ------
    `DomainError` if the week is invalid.
    """
    
    try: 
        
        d = date.fromisoformat(week)
        if d.isoformat() != week or d.weekday() != 0: raise ValueError
        
    except (ValueError, TypeError): raise DomainError("Week must be an ISO date, e.g. 2026-10-30")
    
    return week

def connected(matches: List[dict], ids: list) -> bool:
    
    """
    Checks connectivity among participating players, treating players as graph nodes.

    Arguments
    ---------
    matches : `List[dict]`
        The matches played.
    ids : `list`
        The player IDs.

    Returns
    -------
    `bool` if the group of players is connectedd.
    """
    
    if not ids: return True
    adjacency = defaultdict(set)
    
    for m in matches:
        
        group = [m[f"player{i}"] for i in range(1, 5)]
        for p in group: adjacency[p].update(group)
    
    seen, stack = set(), [ids[0]]
    
    while stack:
        
        p = stack.pop()
        
        if p not in seen:
        
            seen.add(p)
            stack.extend(adjacency[p] - seen)
    
    return set(ids) <= seen


def natural_key(value): return [int(p) if p.isdigit() else p for p in re.split(r'(\d+)', value)]
