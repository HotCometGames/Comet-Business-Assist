"""Fail-closed Railway settings; local mode remains loopback-only."""
import os
import re
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class Deployment:
    cloud: bool = False
    host: str = ""
    access_key: str = ""
    scheduler_token: str = ""
    database: Path = Path("data/comet.db")

    @property
    def origin(self):
        return "https://" + self.host

    @classmethod
    def from_env(cls):
        mode=os.getenv("COMET_DEPLOYMENT","local")
        if mode not in {"local","railway"}:
            raise ValueError("COMET_DEPLOYMENT must be local or railway")
        if mode=="local":
            if os.getenv("RAILWAY_PROJECT_ID") or os.getenv("RAILWAY_ENVIRONMENT_ID"):
                raise ValueError("Railway requires COMET_DEPLOYMENT=railway")
            return cls(database=Path(os.getenv("COMET_DB","data/comet.db")))
        host=os.getenv("COMET_PUBLIC_HOST") or os.getenv("RAILWAY_PUBLIC_DOMAIN","")
        if not re.fullmatch(r"[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+",host):
            raise ValueError("Set COMET_PUBLIC_HOST to the generated Railway hostname (no scheme)")
        key=os.getenv("COMET_ACCESS_KEY","")
        scheduler=os.getenv("COMET_SCHEDULER_TOKEN","")
        if len(key)<32 or (scheduler and (len(scheduler)<32 or scheduler==key)):
            raise ValueError("A unique random access key of at least 32 characters is required; scheduler key must be distinct")
        volume=os.getenv("RAILWAY_VOLUME_MOUNT_PATH","")
        if not volume or not Path(volume).is_absolute() or not Path(volume).is_dir():
            raise ValueError("Attach a Railway persistent volume before deploying")
        if not os.access(volume,os.W_OK):
            raise ValueError("Railway volume is not writable")
        if os.getenv("COMET_MODEL","preview")=="ollama":
            raise ValueError("Local Ollama is not supported in Railway cloud mode")
        if os.getenv("COMET_EMAIL_ENABLED","false").lower()=="true":
            raise ValueError("SMTP is local-only; Railway free hosting uses the dashboard outbox")
        return cls(True,host.lower(),key,scheduler,Path(volume)/"comet.db")
