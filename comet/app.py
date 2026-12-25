"""Local dashboard and authenticated Railway cloud API."""
import os
import hmac
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from comet.core.store import Store
from comet.core.engine import Engine, REGISTRY
from comet.core.deployment import Deployment
from comet.core.auth import Auth, COOKIE, SESSION_AGE
from comet.core.models import remote_cap, ProviderError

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

class LoginRequest(BaseModel):
    access_key:str=Field(min_length=1,max_length=512)

def create_app(path=None, start_worker=True, deployment=None):
    config=deployment or Deployment.from_env()
    store=Store(path or config.database)
    auth=Auth(config.access_key) if config.cloud else None
    engine=Engine(store)
    @asynccontextmanager
    async def lifespan(app):
        if start_worker: engine.start()
        yield
        if start_worker: engine.stop()
    app=FastAPI(title="Comet Business Assist",lifespan=lifespan,
                docs_url=None if config.cloud else "/docs",
                redoc_url=None if config.cloud else "/redoc",
                openapi_url=None if config.cloud else "/openapi.json")
    app.state.store=store
    @app.middleware("http")
    async def access_guard(request:Request,call_next):
        route=request.url.path
        host=request.url.hostname
        if config.cloud:
            allowed=host==config.host or (route=="/health" and host=="healthcheck.railway.app")
            origin=config.origin
        else:
            allowed=host in ("localhost","127.0.0.1","::1","testserver")
            origin=str(request.base_url).rstrip("/")
        if not allowed:
            return JSONResponse({"detail":"Host not allowed"},403)
        if route=="/api/login" and request.method=="POST":
            # A bounded request body prevents obvious unauthenticated memory abuse.
            length=request.headers.get("content-length","")
            if not length.isdigit() or int(length)>4096:
                return JSONResponse({"detail":"Invalid request size"},413)
        if request.method not in ("GET","HEAD","OPTIONS") and route!="/api/scheduler/tick":
            if request.headers.get("x-comet-local")!="1":
                return JSONResponse({"detail":"Missing request header"},403)
            supplied_origin=request.headers.get("origin")
            if (config.cloud and supplied_origin!=origin) or (supplied_origin and supplied_origin!=origin):
                return JSONResponse({"detail":"Cross-origin request blocked"},403)
        if config.cloud:
            public=route in {"/health","/login","/login.js","/style.css","/api/login","/api/scheduler/tick"}
            if not public and not auth.verify(request.cookies.get(COOKIE)):
                if route.startswith("/api/"):
                    return JSONResponse({"detail":"Sign in required"},401)
                return RedirectResponse("/login",status_code=303,headers={"Cache-Control":"no-store"})
        response=await call_next(request)
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["X-Frame-Options"]="DENY"
        response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        response.headers["Cache-Control"]="no-store"
        response.headers["Referrer-Policy"]="no-referrer"
        if config.cloud:
            response.headers["Strict-Transport-Security"]="max-age=31536000"
        return response
    @app.get("/health")
    def health(): return {"status":"ok"}
    @app.get("/login")
    def login_page(request:Request):
        if not config.cloud or auth.verify(request.cookies.get(COOKIE)):
            return RedirectResponse("/",status_code=303)
        return FileResponse(Path(__file__).parent/"static"/"login.html")
    @app.post("/api/login")
    def login(body:LoginRequest):
        if not config.cloud: raise HTTPException(404,"Login unavailable in local mode")
        ok,status=auth.login(body.access_key)
        if not ok: raise HTTPException(status,"Too many attempts; wait a minute" if status==429 else "Invalid access key")
        response=JSONResponse({"ok":True})
        response.set_cookie(COOKIE,auth.issue(),max_age=SESSION_AGE,secure=True,httponly=True,samesite="strict",path="/")
        return response
    @app.post("/api/logout")
    def logout():
        response=JSONResponse({"ok":True})
        response.delete_cookie(COOKIE,path="/",secure=True,httponly=True,samesite="strict")
        return response
    @app.post("/api/scheduler/tick",status_code=202)
    def scheduler_tick(request:Request):
        if not config.cloud or not config.scheduler_token: raise HTTPException(404,"External scheduling disabled")
        supplied=request.headers.get("authorization","")
        if not hmac.compare_digest(supplied.encode(),("Bearer "+config.scheduler_token).encode()):
            raise HTTPException(401,"Unauthorized")
        # Queue due jobs transactionally; the background worker resumes them asynchronously.
        store.schedule_due()
        return {"accepted":True}
    @app.get("/api/status")
    def status():
        try: cap=remote_cap()
        except ProviderError: cap=None
        return {"free_ai_calls_today":store.model_calls_today("tryflama"),
                "free_ai_daily_limit":cap,
                "deployment":"railway" if config.cloud else "local","scheduler_enabled":bool(config.scheduler_token),
                "model":os.getenv("COMET_MODEL","preview"),"live_research":os.getenv("COMET_ENABLE_RESEARCH","false").lower()=="true","email_enabled":os.getenv("COMET_EMAIL_ENABLED","false").lower()=="true","paid_api_enabled":False,"managers":list(REGISTRY)}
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
