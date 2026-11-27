# __init__.py // @toblobs // 21.10.26
# for (rankington)

import uuid
import json
from pathlib import Path

__version__ = "0.2.0"

START_ELO = 1000.0 # starting ranking for new players
K = 32.0 # initial adjustment factor

CSV_HEADERS = ["MatchID", "Player1", "Player2", "Player3", "Player4", "Team1Score", "Team2Score"]
SCHEMA = (Path(__file__).parent / "schema.sql").read_text()
FORMATS = ("doubles", "singles")

ATTENDANCE_POLICY = dict(version = "attendance-v1",
                         minimum_games = 3,
                         gracde_weeks = 1,
                         increment = 15,
                         cap = 30,
                         recovery = 10,
                         scope = "both formats combined")

def uid(): return str(uuid.uuid4())

def dumps(value): return json.dumps(value, separators = (",", ":"), ensure_ascii = False, allow_nan = False)