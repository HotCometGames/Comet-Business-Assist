"""Registry and local polling scheduler; production workers can implement the same interface."""
import threading
import logging
from comet.core.models import provider, ProviderError
from comet.core.notify import flush_one
from comet.managers.social_media.manager import SocialMediaManager

REGISTRY={"social_media":SocialMediaManager()}

class Engine:
    def __init__(self,store):
        self.store=store
        self.stop_event=threading.Event()
        self.thread=None
    def run_once(self):
        self.store.schedule_due()
        job=self.store.claim()
        if job:
            try: REGISTRY[job["manager"]].run(self.store,job,provider(self.store))
            except ProviderError as exc: self.store.fail(job["id"],str(exc))
            except Exception as exc: self.store.fail(job["id"],type(exc).__name__+"; see local logs")
            # No raw model responses/secrets in logs.
        flush_one(self.store)
    def loop(self):
        while not self.stop_event.is_set():
            try: self.run_once()
            except Exception as exc: logging.error("Engine tick failed: %s",type(exc).__name__)
            self.stop_event.wait(3)
    def start(self):
        self.store.recover()
        self.thread=threading.Thread(target=self.loop,daemon=True)
        self.thread.start()
    def stop(self):
        self.stop_event.set()
        if self.thread: self.thread.join(timeout=2)
