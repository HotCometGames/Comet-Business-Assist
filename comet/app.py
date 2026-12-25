"""Local-only API and dashboard."""
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from comet.core.store import Store
from comet.core.engine import Engine, REGISTRY

class Analytic(BaseModel):
    title:str=Field(min_length=1,max_length=200)
    views:int=Field(ge=0,le=10**12)
    likes:int=Field(default=0,ge=0,le=10**12)
    retention:float|None=Field(default=None,ge=0,le=100)
class Profile(BaseModel):
    name:str=Field(min_length=1,max_length=150)
    website:str=Field(default="",max_length=500)
    description:str=Field(default="",max_length=3000)
    objective:str=Field(min_length=1,max_length=1000)
    audience:str=Field(default="",max_length=1000)
    tone:str=Field(default="Clear and conversational",max_length=300)
    platforms:list[Literal["YouTube","Instagram","TikTok","LinkedIn","X"]]=Field(default=["YouTube"],max_length=5)
    videos_per_week:int=Field(default=3,ge=1,le=7)
    auto_schedule:bool=False
    competitor_channels:list[str]=Field(default_factory=list,max_length=5)
    research_notes:str=Field(default="",max_length=12000)
    analytics:list[Analytic]=Field(default_factory=list,max_length=100)
    @field_validator("competitor_channels")
    @classmethod
    def channels_valid(cls, value):
        if any(not re.fullmatch(r"UC[A-Za-z0-9_-]{22}",x) for x in value): raise ValueError("Use YouTube channel IDs beginning UC")
        return value
class RunRequest(BaseModel):
    profile_id:str
    manager:Literal["social_media"]="social_media"
class Action(BaseModel):
    action:Literal["retry","recorded","dismiss"]

def create_app(path=None, start_worker=True):
    store=Store(path or os.getenv("COMET_DB","data/comet.db"))
    engine=Engine(store)
    @asynccontextmanager
    async def lifespan(app):
        if start_worker: engine.start()
        yield
        if start_worker: engine.stop()
    app=FastAPI(title="Comet Business Assist",lifespan=lifespan)
    app.state.store=store
    @app.middleware("http")
    async def local_guard(request:Request,call_next):
        if request.url.hostname not in ("localhost","127.0.0.1","::1","testserver"):
            return JSONResponse({"detail":"Local access only"},403)
        if request.method not in ("GET","HEAD","OPTIONS"):
            if request.headers.get("x-comet-local")!="1":
                return JSONResponse({"detail":"Missing local request header"},403)
            origin=request.headers.get("origin")
            if origin and origin!=str(request.base_url).rstrip("/"):
                return JSONResponse({"detail":"Cross-origin request blocked"},403)
        response=await call_next(request)
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["X-Frame-Options"]="DENY"
        response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'"
        return response
    @app.get("/api/status")
    def status():
        return {"model":os.getenv("COMET_MODEL","preview"),"live_research":os.getenv("COMET_ENABLE_RESEARCH","false").lower()=="true","email_enabled":os.getenv("COMET_EMAIL_ENABLED","false").lower()=="true","paid_api_enabled":False,"managers":list(REGISTRY)}
    @app.get("/api/profiles")
    def profiles(): return store.profiles()
    @app.post("/api/profiles")
    def create(profile:Profile): return {"id":store.save_profile(profile.model_dump())}
    @app.put("/api/profiles/{profile_id}")
    def update(profile_id:str,profile:Profile):
        if not any(p["id"]==profile_id for p in store.profiles()): raise HTTPException(404,"Unknown profile")
        return {"id":store.save_profile(profile.model_dump(),profile_id)}
    @app.get("/api/jobs")
    def jobs(): return store.jobs()
    @app.post("/api/jobs")
    def run(body:RunRequest):
        try: return {"id":store.enqueue(body.profile_id,body.manager)}
        except KeyError: raise HTTPException(404,"Unknown business")
    @app.get("/api/jobs/{job_id}")
    def job(job_id:str):
        try: return store.get_job(job_id)
        except KeyError: raise HTTPException(404,"Unknown job")
    @app.post("/api/jobs/{job_id}/action")
    def action(job_id:str,body:Action):
        try: store.transition(job_id,body.action)
        except KeyError: raise HTTPException(404,"Unknown job")
        except ValueError as exc: raise HTTPException(409,str(exc))
        return {"ok":True}
    @app.get("/api/outbox")
    def outbox(): return store.outbox()
    app.mount("/",StaticFiles(directory=Path(__file__).parent/"static",html=True),name="dashboard")
    return app
