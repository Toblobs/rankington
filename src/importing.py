# importing.py // @toblobs // 21.10.26
# for (rankington)

import csv
import io
import json

from .core import DomainError, name_key, validate_week

class Importing:
    
    def parse_csv(self, db, week, text):
        
        if len(text.encode("utf-8")) > 2_000_000: raise DomainError("CSV exceeds 2 MB", 413)
        
        lookup = {
            name_key(n): p["id"]
            for p in self._players(db)
            for n in [p["name"], *p["aliases"]]
        }
        
        try:
            
            reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), strict = True)
            required = {"MatchID", "Player1", "Player2", "Team1Score", "Team2Score"}
            allowed = required | {"Player3", "Player4", "Format"}
            
            if (not reader.fieldnames or not required <= set(reader.fieldnames) or set(reader.fieldnames) - allowed or len(reader.fieldnames) != len(set(reader.fieldnames))):
                raise DomainError("CSV needs MatchID,Player1,Player2,Player3,Player4,Team1Score,Team2Score; optionally Format")
            
            rows = []
            ids = set()
            
            for line, r in enumerate(reader, 2):
                
                if None in r or any(v is None for v in r.values()): raise DomainError(f"Row {line}: incorrect column count")
                
                fmt = (r.get("Format") or "doubles").strip().lower()
                
                try:
                    
                    names = [r.get("Player" + str(i), "").strip() for i in range(1, 5)]
                    if fmt == "singles" and any(names[2:]): raise DomainError(f"Row {line}: leave Player3 and Player4 blank for singles")
                    
                    count = 4 if fmt == "doubles" else 2
                    p = [lookup[name_key(n)] for n in names[:count]]
                    team1, team2 = ((p[:2], p[2:]) if fmt == "doubles" else (p[:1], p[1:]))
                    
                    body = dict(
                        match_id = r["MatchID"].strip(),
                        format = fmt,
                        team1 = team1,
                        team2 = team2,
                        team1_score = int(r["Team1Score"]),
                        team2_score = int(r["Team2Score"]),
                    )
                    
                    if not body["match_id"]: raise DomainError(f"Row {line}: MatchID is required")
                    self.validate_match(db, week, body)
                    
                except KeyError as exc:
                    raise DomainError(f"Row {line}: unknown player name or alias: {exc}")
                
                except ValueError:
                    raise DomainError(f"Row {line}: scores must be integers")
                
                if body["match_id"] in ids:
                    raise DomainError(f"Row {line}: duplicate MatchID")
                
                ids.add(body["match_id"])
                rows.append(body)
                
                if len(rows) > 10000: raise DomainError("Maximum 10,000 matches per week")
                
        except csv.Error as exc:
            raise DomainError("Invalid CSV: " + str(exc))
        if not rows:
            raise DomainError("CSV has no matches")
        
        return rows

    @staticmethod
    def _canonical(rows):
        
        def one(m):
            a, b = tuple(sorted(m["team1"])), tuple(sorted(m["team2"]))
            x, y = m["team1_score"], m["team2_score"]
            
            if a > b: a, b, x, y = b, a, y, x
            return m["match_id"], m["format"], a, b, x, y

        return sorted(one(m) for m in rows)

    @staticmethod
    def _insert_csv(db, week, rows, offset = 0):
        
        for i, m in enumerate(rows, offset):
            if db.execute("SELECT 1 FROM Matches WHERE id=?", (m["match_id"],)).fetchone():
                raise DomainError("Match ID already exists: " + m["match_id"], 409)
            
            db.execute("INSERT INTO Matches(id,week,format,team1,team2,score1,score2,sequence) VALUES(?,?,?,?,?,?,?,?)",
                (m["match_id"], week, m["format"], json.dumps(m["team1"]), json.dumps(m["team2"]), m["team1_score"], m["team2_score"], i,),)

    def draft_csv(self, week, text, revision, actor = "admin"):
        
        with self.connection(True) as db:
            
            self._draft_guard(db, week, revision)
            rows = self.parse_csv(db, week, text)
            existing = {m["match_id"]: m for m in self._matches(db, week)}
            
            add = []
            
            for m in rows:
                
                if m["match_id"] not in existing: add.append(m)
                elif self._canonical([m]) != self._canonical([existing[m["match_id"]]]): raise DomainError("Match ID has different scores. Edit that match instead.", 409)
            
            offset = db.execute("SELECT COALESCE(MAX(sequence),0)+1 FROM Matches WHERE week=?", (week,)).fetchone()[0]
            self._insert_csv(db, week, add, offset)
            
            if add:
                self._advance(db, week)
                self.audit(db, actor, "draft_csv", dict(week = week, added = len(add)))
                
                
        return dict(status = "saved", added = len(add))

    def import_week(self, week, text, preview = False, replace = False, actor = "api", expected_revision = None,):
        
        validate_week(week)
        
        with self.connection(True) as db:
            
            old = db.execute("SELECT * FROM Weeks WHERE week=?", (week,)).fetchone()
            rows = self.parse_csv(db, week, text)
            existing = self._matches(db, week)
            revision = int(self.meta(db, "data_revision", 0))
            
            if expected_revision is not None and expected_revision != revision:
                raise DomainError("Data changed. Preview again.", 409)
            
            if old and old["status"] == "draft":
                raise DomainError("This is a draft, use the draft CSV endpoint.", 409)
            
            if old and self._canonical(existing) == self._canonical(rows):
                return dict(status = "already_imported", week = week, matches = len(rows))
            
            if old and not replace:
                raise DomainError("Week already imported. Use correction preview.", 409)
            
            if not old and replace:
                raise DomainError("Week not found", 404)
            
            if replace and not preview and expected_revision is None:
                raise DomainError("Correction requires the data_revision returned by preview", 409)
            
            if not old:
                
                latest = db.execute("SELECT MAX(week) FROM Weeks WHERE status='published'").fetchone()[0]
                
                if latest and week <= latest:
                    raise DomainError("Import new weeks in chronological order")
                
                if db.execute("SELECT 1 FROM Weeks WHERE status='draft' AND week<?", (week,)).fetchone():
                    raise DomainError("Publish earlier drafts first", 409)
                
                db.execute("INSERT INTO Weeks(week,status) VALUES(?,'published')", (week,))
                
            else:
                db.execute("DELETE FROM Matches WHERE week=?", (week,))
                
            self._insert_csv(db, week, rows)
            data = self._compute(db)
            
            result = dict(status = "preview" if preview else "imported", week = week, matches = len(rows), data_revision = revision, ratings = [r for r in data["ratings"] if r["week"] >= week], recalculated_weeks = [w["week"] for w in data["weeks"] if w["week"] >= week],)
            
            if preview: db.rollback()
            
            else:
                self._advance(db, week)
                result["run_id"] = self._publish_run(db, "correction" if replace else "import")
                
                self.audit(db, actor, "replace_week" if replace else "import_week", dict(week = week, matches = len(rows), before = existing),)
                
            return result