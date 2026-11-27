# src > api.py // @toblobs // 27.11.26
# for (rankington)

import json
import io
import hmac
import os
import csv
import sqlite3
from contextlib import asynccontextmanager
from typing import Literal, Optional
import logging
import tempfile
from pathlib import Path

from fastapi import Body, FastAPI, Depends, File, Header, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict
from starlette.concurrency import run_in_threadpool

from .charts import history_chart
from .core import DomainError
from .store import Store
from .scheduling import schedule
from .predictions import grid

from .__init__ import __version__

## pydantic models

Format = Literal['doubles','singles']

class Input(BaseModel):
    model_config = ConfigDict(extra = 'forbid')
    
class PlayerInput(Input):
    name: str = Field(min_length = 1,max_length = 100)
    joined_after_week: str | None = None
    
class PlayerEdit(Input):
    name: str | None = None
    aliases: list[str] | None = Field(default = None, max_length = 20)
    archived: bool | None = None
    
class Revision(Input):
    revision: int = Field(ge = 0)
    
class Credit(Input):
    player_id: str
    reason: str = Field(min_length = 1, max_length = 500)
    
class WeekInput(Input):
    week: str
    attendance_counts: bool = True
    
class WeekEdit(Revision):
    attendance_counts: bool | None = None
    credits: list[Credit] | None = None
    
class SessionInput(Revision):
    title: str = Field(default = 'Session', min_length = 1, max_length = 100)
    date: str
    attendance: list[str] = Field(default_factory = list, max_length = 100)
    
class MatchInput(Revision):
    match_id: str | None = Field(default = None, max_length = 100)
    session_id: str | None = None
    format: Format = 'doubles'
    team1: list[str] = Field(min_length = 1, max_length = 2)
    team2: list[str] = Field(min_length = 1, max_length = 2)
    team1_score: int = Field(ge = 0, strict = True)
    team2_score: int = Field(ge = 0, strict = True)
    
class PublishInput(Revision):
    data_revision : int = Field(ge = 0)
    
class ScheduleInput(Input):
    player_ids: list[str] = Field(min_length = 2, max_length = 24)
    mode: Literal['balanced','matchmaking','round-robin'] = 'balanced'
    rounds: int = Field(default = 7, ge = 1, le = 30)
    seed: int = 0
    format: Format = 'doubles'
    courts: int = Field(default = 1, ge = 1, le = 12)
    
class SavedSchedule(Revision):
    settings: ScheduleInput
    
class ModelInput(Input):
    name: str = Field(min_length = 1, max_length = 100)
    engine: str = 'average-batch-elo-v1'
    parameters: dict[str,float]
    
class ReplayInput(Input):
    preview: bool = True
    model_id: str | None = None
    expected_revision: int | None = None
    
class AttendanceInput(Input):
    attendance_counts: bool
    preview: bool = True
    expected_revision: int | None = None

## fastAPI app

def create_app(db_path = None, admin_key = None):
    
    path = db_path or os.environ.get("BADMINTON_DB") or "data/badminton.sqlite3"
 
    raw = admin_key if admin_key is not None else ','.join(filter(None,[os.getenv('BADMINTON_ADMIN_KEY', '' ),
                                                                        os.getenv('BADMINTON_ADMIN_KEYS','')]))
  
    
    keys = list(dict.fromkeys(k.strip() for k in raw.split(',') if k.strip()))
    
    @asynccontextmanager
    async def lifespan(app):
        
        app.state.store = Store(path)
        logging.getLogger('uvicorn.error').info('Rankington database: %s',app.state.store.path)
        yield
        
    app = FastAPI(title = "Rankington", version = __version__, lifespan = lifespan,
                  description = "An ELO-like engine tasked with ranking, analysing and generating for my badminton group.") 
    
    origins = [s.strip() for s in os.getenv('RANKINGTON_CORS_ORIGINS','https://rankington.toblobs.dev').split(',') if s.strip()]
    
    app.add_middleware(CORSMiddleware, allow_origins = origins, allow_methods = ['GET','POST','PUT','PATCH','DELETE'], 
                                       allow_headers = ['Content-Type','X-API-KEY'], allow_credentials = False)
    
    @app.middleware('http')
    async def headers(request, call_next):
        
        response = await call_next(request)
        
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self' https://rankington-api.toblobs.dev; font-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
        
        if request.url.path in ('/docs', '/redoc'): del response.headers['Content-Security-Policy'] # let fastAPI handle
        
        response.headers['Cache-Control'] = 'no-store' if request.headers.get('x-api-key') or not request.url.path.startswith('/assets/') else 'public, max-age=3600'
        
        return response
    
    def store(request: Request): return request.app.state.store
    
    def admin(x_api_key: str | None = Header(default = None)):
        
        if not keys: raise DomainError('Administrator keys are not configured',503)

        if x_api_key:
            
            for i, k in enumerate(keys):
                if hmac.compare_digest(x_api_key.encode(), k.encode()): return 'admin-' + str(i + 1)

        raise DomainError('Invalid or missing X-API-KEY', 401)
    
    @app.exception_handler(DomainError)
    async def domain_error(request, exc): return JSONResponse(status_code = exc.status, content = {"detail": str(exc)})

    @app.exception_handler(sqlite3.OperationalError)
    async def db_error(request, exc):
        if "locked" in str(exc).lower() or "busy" in str(exc).lower(): return JSONResponse(status_code = 503, content = {"detail": "Database busy - retry the same request safely"}, headers = {"Retry-After": "2"})
        raise exc # server logging retains traceback
    
    @app.get("/health")
    def health(db: Store = Depends(store)):
        with db.connection() as conn: conn.execute("SELECT 1").fetchone()
        return {"status": "ok"}

    @app.get('/auth/check')
    def check(actor: str = Depends(admin)): return dict(authenticated = True, actor = actor)
    
    @app.get('/snapshot')
    def snapshot(run_id: str | None = None, db: Store = Depends(store)): return db.snapshot(run_id)
    
    @app.get("/players")
    def players(db: Store = Depends(store)): return db.players()
    
    @app.post('/players',status_code=201)
    def add_player(body: PlayerInput, actor: str = Depends(admin), db: Store = Depends(store)): return db.create_player(**body.model_dump(), actor = actor)
    
    @app.patch('/players/{pid}')
    def edit_player(pid: str, body: PlayerEdit, actor: str = Depends(admin), db: Store = Depends(store)): return db.edit_player(pid,body.model_dump(exclude_none=True),actor)
    
    @app.get('/weeks')
    def weeks(db: Store = Depends(store)): return db.weeks()

    def leaderboard(week: str | None = None, format: Format = 'doubles', sort: Literal['competition','skill'] = 'competition', run_id: str | None = None, db: Store = Depends(store)): return db.leaderboard(week, format, sort, run_id)
    
    @app.get('/players/{pid}/history')
    def history(pid: str, format: Format = 'doubles', run_id: str | None = None, db: Store = Depends(store)): return db.history(pid, format, run_id)
    
    @app.get('/matches')
    def matches(week: str | None = None, format: Format | None = None, player_id: str | None = None, limit: int = Query(100, ge = 1, le = 10000), offset: int = Query(0, ge = 0), run_id: str | None = None, db: Store = Depends(store)): return db.matches(week, limit, offset, format, player_id, run_id)
    
    @app.get('/weeks/{week}/insights')
    def insights(week: str, format: Format = 'doubles', run_id: str | None = None, db: Store = Depends(store)): return db.insights(week, format, run_id)
    
    @app.get('/predictions')
    def predictions(player_ids: list[str] = Query(...), format: Format = 'doubles', week: str | None = None, run_id: str | None = None, db: Store = Depends(store)): return grid(db,player_ids,format,week,run_id)
    
    @app.post('/schedule')
    def make_schedule(body: ScheduleInput, db: Store = Depends(store)): return schedule(db, **body.model_dump())
    
    @app.get('/models')
    def models(db: Store = Depends(store)): return db.models()
    
    @app.get('/runs')
    def runs(db: Store = Depends(store)): return db.runs()
    
    @app.post('/models', status_code = 201)
    def add_model(body: ModelInput, actor: str = Depends(admin), db: Store = Depends(store)): return db.add_model(body.model_dump(),actor)
    
    @app.post('/ratings/recalculate')
    def replay(body: ReplayInput, actor: str = Depends(admin), db: Store = Depends(store)):
        if not body.preview and body.expected_revision is None: raise DomainError('Preview before submitting expected_revision',409)
        return db.rerate(**body.model_dump(), actor = actor)
    
    @app.get('/drafts')
    def drafts(actor: str = Depends(admin), db: Store = Depends(store)): return db.drafts()
    
    @app.post('/drafts',status_code = 201)
    def create_draft(body: WeekInput, actor : str = Depends(admin), db: Store = Depends(store)): return db.create_week(body.week, body.attendance_counts, actor)
    
    @app.get('/drafts/{week}')
    def draft(week: str, actor: str = Depends(admin), db: Store = Depends(store)): return db.draft(week)
    
    @app.patch('/drafts/{week}')
    def edit_week(week: str, body: WeekEdit, actor: str = Depends(admin), db: Store = Depends(store)): return db.edit_week(week,body.model_dump(exclude_none = True),actor)
    
    @app.post('/drafts/{week}/sessions')
    def add_session(week : str, body: SessionInput, actor: str = Depends(admin), db: Store = Depends(store)): return db.add_session(week,body.model_dump(), actor)
    
    @app.post('/drafts/{week}/matches')
    def add_match(week: str, body: MatchInput, actor: str = Depends(admin), db: Store = Depends(store)): return db.save_match(week,body.model_dump(), actor)
    
    @app.delete('/drafts/{week}/matches/{mid}')
    def delete_match(week: str, mid: str, revision: int, actor: str = Depends(admin), db: Store = Depends(store)): return db.delete_match(week, mid, revision, actor)
    
    @app.post('/drafts/{week}/sessions/{sid}/schedule')
    def session_schedule(week: str, sid: str, body: SavedSchedule, actor: str = Depends(admin), db: Store = Depends(store)):
        result = schedule(db, **body.settings.model_dump())
        return db.save_schedule(week, sid, body.revision, result, actor)
    
    @app.post('/drafts/{week}/cancel')
    def cancel_week(week: str, body: Revision, actor: str = Depends(admin), db: Store = Depends(store)): return db.set_draft_status(week, body.revision, 'cancelled', actor)
    
    @app.post('/drafts/{week}/reopen')
    def reopen_week(week: str, body: Revision, actor: str = Depends(admin), db: Store = Depends(store)): return db.set_draft_status(week, body.revision, 'draft', actor)
    
    @app.get('/drafts/{week}/preview')
    def preview(week: str, actor: str = Depends(admin), db: Store = Depends(store)): return db.preview_week(week)
    
    @app.post('/drafts/{week}/publish')
    def publish(week: str, body: PublishInput, actor: str = Depends(admin), db: Store = Depends(store)): return db.publish_week(week, body.revision, body.data_revision, actor)
    
    @app.post('/weeks/{week}/attendance')
    def correct_attendance(week: str, body: AttendanceInput, actor: str = Depends(admin), db: Store = Depends(store)): return db.correct_attendance(week, body.attendance_counts, body.preview, body.expected_revision, actor)
    
    async def text_file(file):
        
        try:
            raw = await file.read(2_000_001)
            if len(raw) > 2_000_000: raise DomainError('CSV exceeds 2 MB', 413)
            
            try: return raw.decode('utf-8-sig')
            except UnicodeDecodeError: raise DomainError('CSV must be UTF-8')
            
        finally: await file.close()
    
    @app.post('/drafts/{week}/import')
    async def draft_csv(week: str, revision: int, file: UploadFile = File(...), actor: str = Depends(admin), db: Store = Depends(store)):
        return await run_in_threadpool(db.draft_csv, week, await text_file(file), revision, actor)
    
    @app.post('/weeks/{week}/import')
    async def import_csv(week: str, preview: bool = False, file: UploadFile = File(...), actor: str = Depends(admin), db: Store = Depends(store)):
        return await run_in_threadpool(db.import_week, week, await text_file(file), preview = preview, actor = actor)
    
    @app.put('/weeks/{week}/import')
    async def replace_csv(week: str, preview: bool = True, expected_revision: int | None = None, file: UploadFile = File(...), actor: str = Depends(admin), db: Store = Depends(store)):
        return await run_in_threadpool(db.import_week, week, await text_file(file), preview = preview, replace = True, expected_revision = expected_revision, actor = actor)
    
    @app.get('/export/matches.csv')
    def export(week: str | None = None, format: Format | None = None, db: Store = Depends(store)):
        
        out = io.StringIO()
        
        writer = csv.writer(out)
        writer.writerow(['MatchID', 'Player1', 'Player2', 'Player3', 'Player4', 'Team1Score', 'Team2Score', 'Format'])
        
        def safe(s): return "'" + s if s[:1] in ('=', '+', '-', '@', '\t', '\r') else s
        
        for m in db.matches(week, 1000000, format = format):
            
            names = m['team1_names'] + m['team2_names']
            names += [''] * (4 - len(names))
            
            writer.writerow([safe(m['match_id']), *[safe(n) for n in names], m['score1'], m['score2'], m['format']])
        
        return Response(out.getvalue(), media_type = 'text/csv', headers = {'Content-Disposition': 'attachment; filename="matches.csv"'})
    
    @app.get('/charts/ratings.{image_format}')
    def chart(image_format: Literal['svg', 'png'], player_ids: list[str] = Query(...), format: Format = 'doubles', run_id: str | None = None, week: str | None = None, db: Store = Depends(store)):
        return Response(history_chart(db, player_ids, image_format), media_type = 'image/png' if image_format == 'png' else 'image/svg+xml')
    
    @app.get('/admin/audit')
    def audit(actor: str = Depends(admin), db: Store = Depends(store)):
        with db.connection() as conn: return [dict(r, payload = json.loads(r['payload'])) for r in conn.execute('SELECT * FROM Audit ORDER BY id DESC LIMIT 200')]
    
    @app.get('/admin/backup')
    def backup(actor: str = Depends(admin), db: Store = Depends(store)):
        
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory) / 'rankington.sqlite3'
            db.backup(dest)
            data = dest.read_bytes()
            
        return Response(data, media_type = 'application/vnd.sqlite3', headers = {'Content-Disposition': 'attachment; filename="rankington-backup.sqlite3"'})
    
    web = Path(__file__).resolve().parent.parent / "src" / "web"

    if not (web / "index.html").is_file(): raise RuntimeError(f"Website files not found. Expected: {web / 'index.html'}")
    
    app.mount(
        "/",
        StaticFiles(directory = str(web), html = True),
        name = "website",
    ) 

    return app

app = create_app()