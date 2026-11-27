# editing.py // @toblobs // 21.10.26
# for (rankington)

import json
import uuid
from datetime import date, timedelta

from .core import DomainError, name_key, valid_score, validate_week
from .__init__ import *

class Editing:
    
    def create_player(self, name, joined_after_week = None, actor = "admin"):
        
        name = " ".join(name.split())
        if not 1 <= len(name) <= 100: raise DomainError("Player name must have 1-100 characters")
        
        with self.connection(True) as db:
            
            if any(name_key(name) in [p["name_key"], *[name_key(a) for a in p["aliases"]]] for p in self._players(db)):
                raise DomainError("Name/alias already registered", 409)
            
            latest = (db.execute("SELECT MAX(week) FROM Weeks WHERE status='published'").fetchone()[0] or "")
            joined = latest if joined_after_week is None else joined_after_week
            if joined: validate_week(joined)
            
            pid = uid()
            db.execute("INSERT INTO Players(id,name,name_key,joined_after_week) VALUES(?,?,?,?)", (pid, name, name_key(name), joined),)
            
            self.bump(db)
            self._publish_run(db, "players")
            self.audit(db, actor, "create_player", dict(player_id = pid, name = name))
            
            return next(p for p in self._players(db) if p["id"] == pid)

    def edit_player(self, pid, body, actor = "admin"):
        
        with self.connection(True) as db:
        
            players = self._players(db)
            
            p = next((p for p in players if p["id"] == pid), None)
            if not p: raise DomainError("Player not found", 404)
            
            name = " ".join(body.get("name", p["name"]).split())
            aliases = [" ".join(a.split()) for a in body.get("aliases", p["aliases"])]
            keys = [name_key(n) for n in [name, *aliases]]
            
            if (any(not 1 <= len(n) <= 100 for n in [name, *aliases]) or len(set(keys)) != len(keys) or len(aliases) > 20):
                raise DomainError("Use distinct names and aliases, each 1-100 characters")
            
            others = {name_key(n) for other in players if other["id"] != pid for n in [other["name"], *other["aliases"]]}
            
            if set(keys) & others: raise DomainError("Name or alias already registered", 409)
            
            db.execute("UPDATE Players SET name=?,name_key=?,aliases=?,archived=? WHERE id=?", (name, keys[0], dumps(aliases), int(body.get("archived", p["archived"])), pid,),)

            self.bump(db)
            self._publish_run(db, "players")
            self.audit(db, actor, "edit_player", dict(before = p, after = body))
            
        return self.players()

    def create_week(self, week, counts = True, actor = "admin"):
        
        validate_week(week)
        
        with self.connection(True) as db:
            
            if db.execute("SELECT 1 FROM Weeks WHERE week=?", (week,)).fetchone(): raise DomainError("Week already exists", 409)
            latest = db.execute("SELECT MAX(week) FROM Weeks WHERE status='published'").fetchone()[0]
            if latest and week <= latest:raise DomainError("Create new draft weeks after the latest published week")
            
            db.execute("INSERT INTO Weeks(week,attendance_counts) VALUES(?,?)", (week, int(counts)),)
            self.bump(db)
            self.audit(db, actor, "create_week", dict(week = week, attendance_counts = counts))
            
        return self.draft(week)

    def drafts(self):
        
        with self.connection() as db:
            return [dict(w) for w in db.execute("SELECT * FROM Weeks WHERE status IN ('draft','cancelled') ORDER BY week")]

    def draft(self, week):
        
        with self.connection() as db:
            
            w = db.execute("SELECT * FROM Weeks WHERE week=?", (week,)).fetchone()
            if not w:raise DomainError("Week not found", 404)
            
            return dict(
                w,
                matches = self._matches(db, week),
                sessions = [dict(r, attendance = json.loads(r["attendance"]),  schedule = json.loads(r["schedule"]),) for r in db.execute("SELECT * FROM Sessions WHERE week=? ORDER BY date,id", (week,))],
                credits = [dict(r) for r in db.execute("SELECT * FROM Credits WHERE week=?", (week,))],
                data_revision = int(self.meta(db, "data_revision", 0)),
            )

    @staticmethod
    def _draft_guard(db, week, revision):
        
        w = db.execute("SELECT * FROM Weeks WHERE week=?", (week,)).fetchone()
        
        if not w: raise DomainError("Week not found", 404)
        if w["status"] != "draft": raise DomainError("Week already published - use coreection preview", 409)
        if revision != w["revision"]: raise DomainError("Draft changed in another window, reload before editing.", 409)
        
        return w

    def _advance(self, db, week):
        
        db.execute("UPDATE Weeks SET revision=revision+1 WHERE week=?", (week,))
        self.bump(db)

    def edit_week(self, week, body, actor = "admin"):
        
        with self.connection(True) as db:
            
            self._draft_guard(db, week, body["revision"])
            
            if "attendance_counts" in body:
                db.execute("UPDATE Weeks SET attendance_counts=? WHERE week=?", (int(body["attendance_counts"]), week),)
                
            if "credits" in body:
                
                known = {p["id"] for p in self._players(db)}
                
                if len({c["player_id"] for c in body["credits"]}) != len(body["credits"]):
                    raise DomainError("Duplicate attendance credit")
                
                if any(c["player_id"] not in known or not c["reason"].strip()  or len(c["reason"]) > 500 for c in body["credits"]): 
                    raise DomainError("Credit needs a known player and a reason (1-500 characters)"
)
                db.execute("DELETE FROM Credits WHERE week=?", (week,))
                db.executemany("INSERT INTO Credits VALUES(?,?,?)", [(week, c["player_id"], c["reason"]) for c in body["credits"]],)
                
            self._advance(db, week)
            self.audit(db, actor, "edit_week", dict(week = week, changes = body))
        
        return self.draft(week)

    def add_session(self, week, body, actor = "admin"):
        
        validate_week(week)
        
        try:
            day = date.fromisoformat(body.get("date", week))
            
        except ValueError:
            raise DomainError("Invalid session date")
        
        start = date.fromisoformat(week)
        
        if not start <= day < start + timedelta(days = 7):
            raise DomainError("Session date must fall within this Monday-Sunday week")
        
        title = body.get("title", "Session").strip()
        
        if not 1 <= len(title) <= 100:
            raise DomainError("Session title needs 1-100 characters")
        
        with self.connection(True) as db:
            
            self._draft_guard(db, week, body["revision"])
            ids = body.get("attendance", [])
            
            if not set(ids) <= {p["id"] for p in self._players(db)}:
                raise DomainError("Unknown attendee")
            
            sid = uid()
            db.execute("INSERT INTO Sessions(id,week,title,date,attendance) VALUES(?,?,?,?,?)", (sid, week, title, day.isoformat(), dumps(ids)),)
            
            self._advance(db, week)
            self.audit(db, actor, "add_session", dict(week = week, id = sid))
        
        return self.draft(week)

    def validate_match(self, db, week, body):
        
        fmt = body.get("format", "doubles")
        if fmt not in ("doubles", "singles"): raise DomainError("Invalid format")
        
        n = 2 if fmt == "doubles" else 1
        a, b = body.get("team1", []), body.get("team2", [])
        
        if len(a) != n or len(b) != n or len(set(a + b)) != 2 * n: raise DomainError(f"{fmt.title()} requires {2 * n} distinct players")
        players = {p["id"]: p for p in self._players(db)}
        
        if any(p not in players or players[p]["joined_after_week"] >= week for p in a + b):
            raise DomainError("Unknown player, or player joined after this week")
        
        x, y = body.get("team1_score"), body.get("team2_score")
        if type(x) != int or type(y) != int or not valid_score(x, y): raise DomainError("Score must finish at 11 with a two-point lead, or two clear after 10-10 deuce")
        
        mid = body.get("match_id") or uid()
        if not isinstance(mid, str) or not 1 <= len(mid) <= 100: raise DomainError("Match ID must have 1-100 characters")
        
        return mid, fmt, a, b, x, y

    def save_match(self, week, body, actor = "admin"):
        
        with self.connection(True) as db:
            
            mid, fmt, a, b, x, y = self.validate_match(db, week, body)
            sid = body.get("session_id")
            old = db.execute("SELECT * FROM Matches WHERE id=?", (mid,)).fetchone()
            
            if old and old["week"] != week: raise DomainError("Match ID belongs to another week", 409)
            
            if old and (old["format"], json.loads(old["team1"]), json.loads(old["team2"]), old["score1"], old["score2"], old["session_id"],) == (fmt, a, b, x, y, sid):
                return dict(status = "already_saved", match_id = mid)
            
            self._draft_guard(db, week, body["revision"])
            
            if (sid and not db.execute("SELECT 1 FROM Sessions WHERE id=? AND week=?", (sid, week)).fetchone()):
                raise DomainError("Unknown session")
            
            seq = (old["sequence"] if old else db.execute( "SELECT COALESCE(MAX(sequence),0)+1 FROM Matches WHERE week=?", (week,),).fetchone()[0])
            
            db.execute("INSERT INTO Matches(id,week,session_id,format,team1,team2,score1,score2,sequence) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET session_id=excluded.session_id,format=excluded.format,team1=excluded.team1,team2=excluded.team2,score1=excluded.score1,score2=excluded.score2", (mid, week, sid, fmt, dumps(a), dumps(b), x, y, seq),)
            
            self._advance(db, week)
            
            self.audit(db, actor, "save_match", dict(week = week, before = dict(old) if old else None, after = body),)
            
            return dict(status = "saved", match_id = mid)

    def delete_match(self, week, mid, revision, actor = "admin"):
        
        with self.connection(True) as db:
            self._draft_guard(db, week, revision)
            
            old = db.execute("SELECT * FROM Matches WHERE id=? AND week=?", (mid, week)).fetchone()
            
            if not old: raise DomainError("Match not found", 404)
            
            db.execute("DELETE FROM Matches WHERE id=?", (mid,))
            
            self._advance(db, week)
            self.audit(db, actor, "delete_match", dict(old))
            
        return dict(status = "deleted")

    def save_schedule(self, week, sid, revision, schedule, actor = "admin"):
        
        with self.connection(True) as db:
            
            self._draft_guard(db, week, revision)
            if not db.execute("SELECT 1 FROM Sessions WHERE id=? AND week=?", (sid, week)).fetchone():
                raise DomainError("Session not found", 404)
            
            db.execute("UPDATE Sessions SET schedule=? WHERE id=?", (dumps(schedule), sid))
            
            self._advance(db, week)
            self.audit(db, actor, "save_schedule", dict(week = week, session_id = sid))
            
        return self.draft(week)

    def preview_week(self, week):
        
        with self.connection() as db:
            
            row = db.execute("SELECT * FROM Weeks WHERE week=?", (week,)).fetchone()
            if not row or row["status"] != "draft": raise DomainError("Draft week not found", 404)
            
            earlier = db.execute("SELECT week FROM Weeks WHERE status='draft' AND week<? LIMIT 1", (week,),).fetchone()
            
            if earlier: raise DomainError("Publish the earlier draft " + earlier[0] + " first", 409)
            
            return dict(
                self._compute(db, include_draft = week),
                draft_revision = row["revision"],
                status = "preview",
            )

    def publish_week(self, week, revision, data_revision, actor = "admin"):
        
        with self.connection(True) as db:
            
            self._draft_guard(db, week, revision)
            
            if int(self.meta(db, "data_revision", 0)) != data_revision: raise DomainError("Data changed. Preview the week again.", 409)
            earlier = db.execute("SELECT week FROM Weeks WHERE status='draft' AND week<? LIMIT 1", (week,),).fetchone()
            if earlier: raise DomainError("Publish earlier draft weeks first", 409)
            if not db.execute("SELECT 1 FROM Matches WHERE week=?", (week,)).fetchone(): raise DomainError("Add at least one match before publishing")
            db.execute("UPDATE Weeks SET status='published',revision=revision+1 WHERE week=?", (week,),)
            
            self.bump(db)
            rid = self._publish_run(db, "week")
            
            self.audit(db, actor, "publish_week", dict(week = week, run_id = rid))
            return dict(status = "published", week = week, run_id = rid)

    def correct_attendance(self, week, counts, preview = True, expected_revision = None, actor = "admin"):
        
        with self.connection(True) as db:
            
            if not db.execute("SELECT 1 FROM Weeks WHERE week=? AND status='published'", (week,)).fetchone():
                raise DomainError("Published week not found", 404)
            
            revision = int(self.meta(db, "data_revision", 0))
            if not preview and expected_revision != revision: raise DomainError("Preview this change first - data has changed", 409)
            
            db.execute("UPDATE Weeks SET attendance_counts=? WHERE week=?", (int(counts), week))
            data = self._compute(db)
            
            result = dict(
                status = "preview" if preview else "published",
                data_revision = revision,
                attendance = data["attendance"],
            )
            
            if preview: db.rollback()
            
            else:
                self._advance(db, week)
                result["run_id"] = self._publish_run(db, "attendance-correction")
                self.audit(db, actor, "correct_attendance", dict(week = week, counts = counts))
                
            return result

    def set_draft_status(self, week, revision, status, actor = "admin"):

        with self.connection(True) as db:
            
            row = db.execute("SELECT * FROM Weeks WHERE week=?", (week,)).fetchone()
            
            if not row: raise DomainError("Week not found", 404)
            if row["revision"] != revision: raise DomainError("Week changed, reload before editing", 409)
            
            if status == "cancelled":
                if row["status"] != "draft":
                    raise DomainError("Only a draft can be cancelled", 409)
                
            elif status == "draft":
                if row["status"] != "cancelled":
                    raise DomainError("Only a cancelled week can be reopened", 409)
                
                latest = db.execute("SELECT MAX(week) FROM Weeks WHERE status='published'").fetchone()[0]
                
                if latest and week <= latest:
                    raise DomainError("Cannot reopen a cancelled week after later weeks have been published", 409,)
                
            else:
                raise DomainError("Invalid draft status"
                                  )
            db.execute("UPDATE Weeks SET status=? WHERE week=?", (status, week))
            
            self._advance(db, week)
            
            self.audit(db, actor, "cancel_week" if status == "cancelled" else "reopen_week", dict(week = week),)
            
        return self.draft(week)