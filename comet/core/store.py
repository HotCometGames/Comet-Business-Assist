"""Durable, local SQLite store. One app process; atomic job claims."""
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

def now():
    return time.time()

def uid():
    return uuid.uuid4().hex

class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.tx() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS profiles (
                id TEXT PRIMARY KEY, data TEXT NOT NULL, next_due REAL
            );
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, manager TEXT NOT NULL,
                status TEXT NOT NULL, stage TEXT NOT NULL, snapshot TEXT NOT NULL,
                result TEXT NOT NULL DEFAULT '{}', error TEXT, attempts INTEGER DEFAULT 0,
                created REAL NOT NULL, updated REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL,
                message TEXT NOT NULL, created REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS outbox (
                id TEXT PRIMARY KEY, job_id TEXT UNIQUE NOT NULL, subject TEXT NOT NULL,
                body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', error TEXT,
                created REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS job_status ON jobs(status, created);
            CREATE TABLE IF NOT EXISTS model_usage (
                day TEXT NOT NULL, provider TEXT NOT NULL, calls INTEGER NOT NULL,
                PRIMARY KEY(day,provider)
            );
            """)
    @contextmanager
    def tx(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA journal_mode=WAL")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    @staticmethod
    def event(db, job_id, msg):
        db.execute("INSERT INTO events(job_id,message,created) VALUES(?,?,?)",(job_id,msg,now()))
    def profiles(self):
        with self.tx() as db:
            return [dict(json.loads(r["data"]), id=r["id"], next_due=r["next_due"]) for r in db.execute("SELECT * FROM profiles ORDER BY rowid")]
    def save_profile(self, profile, profile_id=None):
        profile_id = profile_id or uid()
        with self.tx() as db:
            old = db.execute("SELECT * FROM profiles WHERE id=?",(profile_id,)).fetchone()
            due = (old["next_due"] if old else None) if profile["auto_schedule"] else None
            if profile["auto_schedule"] and due is None:
                due = now()
            db.execute("INSERT INTO profiles VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data,next_due=excluded.next_due",(profile_id,json.dumps(profile),due))
        return profile_id
    def _enqueue(self, db, profile, manager):
        active = db.execute("SELECT id FROM jobs WHERE profile_id=? AND manager=? AND status IN ('queued','running')",(profile["id"],manager)).fetchone()
        if active:
            return active["id"]
        job_id=uid()
        ts=now()
        db.execute("INSERT INTO jobs(id,profile_id,manager,status,stage,snapshot,created,updated) VALUES(?,?,?,?,?,?,?,?)",(job_id,profile["id"],manager,"queued","research",json.dumps(profile),ts,ts))
        self.event(db,job_id,"Workflow queued")
        return job_id
    def enqueue(self, profile_id, manager="social_media"):
        with self.tx() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT * FROM profiles WHERE id=?",(profile_id,)).fetchone()
            if not row:
                raise KeyError(profile_id)
            return self._enqueue(db,dict(json.loads(row["data"]), id=profile_id),manager)
    def schedule_due(self):
        with self.tx() as db:
            db.execute("BEGIN IMMEDIATE")
            for row in db.execute("SELECT * FROM profiles WHERE next_due IS NOT NULL AND next_due<=?",(now(),)).fetchall():
                profile=dict(json.loads(row["data"]),id=row["id"])
                self._enqueue(db,profile,"social_media")
                db.execute("UPDATE profiles SET next_due=? WHERE id=?",(now()+604800/profile["videos_per_week"],row["id"]))
    def recover(self):
        with self.tx() as db:
            db.execute("UPDATE jobs SET status=CASE WHEN attempts>=3 THEN 'failed' ELSE 'queued' END,error='Interrupted; recovered on startup',updated=? WHERE status='running'",(now(),))
            # SMTP cannot promise exactly-once delivery across a crash.
            db.execute("UPDATE outbox SET status='uncertain',error='Interrupted during delivery; review before retrying' WHERE status='sending'")
    def claim(self):
        with self.tx() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY created LIMIT 1").fetchone()
            if row:
                db.execute("UPDATE jobs SET status='running', attempts=attempts+1,error=NULL,updated=? WHERE id=?",(now(),row["id"]))
                self.event(db,row["id"],"Workflow started")
                return self.unpack(row)
    @staticmethod
    def unpack(row):
        x=dict(row)
        for field in ("snapshot","result"):
            x[field]=json.loads(x[field])
        return x
    def jobs(self):
        with self.tx() as db:
            return [self.unpack(r) for r in db.execute("SELECT * FROM jobs ORDER BY created DESC LIMIT 100")]
    def get_job(self, job_id):
        with self.tx() as db:
            row=db.execute("SELECT * FROM jobs WHERE id=?",(job_id,)).fetchone()
            if not row:
                raise KeyError(job_id)
            job=self.unpack(row)
            job["events"]=[dict(e) for e in db.execute("SELECT message,created FROM events WHERE job_id=? ORDER BY id",(job_id,))]
            return job
    def checkpoint(self, job_id, stage, result):
        with self.tx() as db:
            db.execute("UPDATE jobs SET stage=?,result=?,updated=? WHERE id=? AND status='running'",(stage,json.dumps(result),now(),job_id))
            self.event(db,job_id,f"Checkpoint: {stage}")
    def complete(self, job_id, result):
        script=result["script"]
        subject=("[Preview] " if result.get("mode")=="preview" else "")+"Recording requested: "+script["title"]
        body=("Preview template only: replace all placeholders and review before recording.\n\n" if result.get("mode")=="preview" else "Review all claims before recording.\n\n")+script["hook"]+"\n\n"+script["script"]+"\n\n"+script["cta"]+"\n\nRecording directions:\n"+"\n".join(script["shots"])
        with self.tx() as db:
            db.execute("UPDATE jobs SET status='awaiting_recording',stage='complete',result=?,updated=? WHERE id=? AND status='running'",(json.dumps(result),now(),job_id))
            db.execute("INSERT OR IGNORE INTO outbox(id,job_id,subject,body,created) VALUES(?,?,?,?,?)",(uid(),job_id,subject,body,now()))
            self.event(db,job_id,"Recording request ready in dashboard and email outbox")
    def fail(self, job_id, error):
        with self.tx() as db:
            db.execute("UPDATE jobs SET status='failed',error=?,updated=? WHERE id=?",(str(error)[:500],now(),job_id))
            self.event(db,job_id,"Workflow failed; review and retry")
    def transition(self, job_id, action):
        with self.tx() as db:
            r=db.execute("SELECT status,attempts FROM jobs WHERE id=?",(job_id,)).fetchone()
            if not r: raise KeyError(job_id)
            if action=="retry" and r["status"]=="failed" and r["attempts"]<3:
                state="queued"
            elif action=="recorded" and r["status"]=="awaiting_recording":
                state="recorded"
            elif action=="dismiss" and r["status"]=="awaiting_recording":
                state="dismissed"
                db.execute("UPDATE outbox SET status='cancelled' WHERE job_id=? AND status='pending'",(job_id,))
            else:
                raise ValueError("Action is unavailable in this state")
            db.execute("UPDATE jobs SET status=?,updated=? WHERE id=?",(state,now(),job_id))
            self.event(db,job_id,f"User action: {action}")
    def outbox(self):
        with self.tx() as db:
            return [dict(r) for r in db.execute("SELECT * FROM outbox ORDER BY created DESC LIMIT 100")]
    def claim_email(self):
        with self.tx() as db:
            db.execute("BEGIN IMMEDIATE")
            r=db.execute("SELECT * FROM outbox WHERE status='pending' ORDER BY created LIMIT 1").fetchone()
            if r:
                db.execute("UPDATE outbox SET status='sending' WHERE id=?",(r["id"],))
                return dict(r)
    def finish_email(self, email_id, status, error=None):
        with self.tx() as db:
            db.execute("UPDATE outbox SET status=?,error=? WHERE id=?",(status,error,email_id))

    def reserve_model_call(self, provider, limit):
        # Charge attempts (including failures) before making any outbound request.
        day=time.strftime("%Y-%m-%d",time.gmtime())
        with self.tx() as db:
            db.execute("BEGIN IMMEDIATE")
            r=db.execute("SELECT calls FROM model_usage WHERE day=? AND provider=?",(day,provider)).fetchone()
            if r and r["calls"]>=limit:
                return False
            db.execute("INSERT INTO model_usage VALUES(?,?,1) ON CONFLICT(day,provider) DO UPDATE SET calls=calls+1",(day,provider))
            return True
    def model_calls_today(self, provider):
        day=time.strftime("%Y-%m-%d",time.gmtime())
        with self.tx() as db:
            r=db.execute("SELECT calls FROM model_usage WHERE day=? AND provider=?",(day,provider)).fetchone()
            return r["calls"] if r else 0
