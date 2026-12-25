import os
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient
from comet.app import create_app
from comet.core.deployment import Deployment
from comet.core.auth import COOKIE, Auth
from comet.core.models import TryFlamaProvider, ProviderError
from comet.core.store import Store
from comet.core.engine import Engine

HOST="comet-test.up.railway.app"
ORIGIN="https://"+HOST
KEY="test-only-owner-access-key-not-a-real-credential"
TOKEN="test-only-scheduler-secret-not-a-real-credential"
HDR={"Origin":ORIGIN,"X-Comet-Local":"1"}

class CloudTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"comet.db"
        self.config=Deployment(True,HOST,KEY,TOKEN,self.path)
        self.env=patch.dict(os.environ,{"COMET_MODEL":"preview","COMET_ENABLE_RESEARCH":"false","COMET_EMAIL_ENABLED":"false"})
        self.env.start()
        self.app=create_app(start_worker=False,deployment=self.config)
        self.client=TestClient(self.app,base_url=ORIGIN,headers=HDR,follow_redirects=False)
    def tearDown(self):
        self.client.close()
        self.env.stop()
        self.tmp.cleanup()
    def sign_in(self):
        r=self.client.post("/api/login",json={"access_key":KEY})
        self.assertEqual(r.status_code,200,r.text)
        self.assertIn("HttpOnly",r.headers["set-cookie"])
        self.assertIn("Secure",r.headers["set-cookie"])
        return r
    def test_auth_and_logout(self):
        self.assertEqual(self.client.get("/").status_code,303)
        self.assertEqual(self.client.get("/api/profiles").status_code,401)
        self.assertEqual(self.client.get("/login").status_code,200)
        self.assertEqual(self.client.post("/api/login",json={"access_key":"incorrect"}).status_code,401)
        self.sign_in()
        self.assertEqual(self.client.get("/").status_code,200)
        self.assertEqual(self.client.get("/api/profiles").status_code,200)
        self.assertEqual(self.client.post("/api/logout",json={}).status_code,200)
        self.assertEqual(self.client.get("/api/profiles").status_code,401)
    def test_cross_origin_and_host(self):
        self.assertEqual(self.client.post("/api/login",headers={"Origin":"https://example.com"},json={"access_key":KEY}).status_code,403)
        self.sign_in()
        self.assertEqual(self.client.get("/api/status",headers={"Host":"other.example.com"}).status_code,403)
        self.assertEqual(self.client.post("/api/profiles",headers={"Origin":"https://example.com"},json={"name":"X","objective":"Y"}).status_code,403)
        self.assertEqual(self.client.get("/health",headers={"Host":"healthcheck.railway.app"}).status_code,200)
        self.assertEqual(self.client.get("/api/status",headers={"Host":"healthcheck.railway.app"}).status_code,403)
    def test_scheduler_is_separate_and_idempotent(self):
        self.sign_in()
        p=self.client.post("/api/profiles",json={"name":"Demo","objective":"Show product","auto_schedule":True})
        self.assertEqual(p.status_code,200)
        self.client.post("/api/logout",json={})
        self.assertEqual(self.client.post("/api/scheduler/tick").status_code,401)
        for _ in range(2):
            r=self.client.post("/api/scheduler/tick",headers={"Authorization":"Bearer "+TOKEN})
            self.assertEqual(r.status_code,202)
        self.assertEqual(len(self.app.state.store.jobs()),1)
        Engine(self.app.state.store).run_once()
        self.assertEqual(self.app.state.store.jobs()[0]["status"],"awaiting_recording")
    def test_rate_limit(self):
        for _ in range(8): self.assertEqual(self.client.post("/api/login",json={"access_key":"bad"}).status_code,401)
        self.assertEqual(self.client.post("/api/login",json={"access_key":"bad"}).status_code,429)
    def test_cookie_tamper_and_rotation(self):
        a=Auth(KEY)
        t=a.issue()
        self.assertTrue(a.verify(t))
        self.assertFalse(a.verify(t[:-1]+("a" if t[-1]!="a" else "b")))
        self.assertFalse(Auth(TOKEN).verify(t))
    def test_config_fails_closed(self):
        with patch.dict(os.environ,{"COMET_DEPLOYMENT":"railway","COMET_PUBLIC_HOST":HOST,"COMET_ACCESS_KEY":KEY,"COMET_SCHEDULER_TOKEN":TOKEN,"RAILWAY_VOLUME_MOUNT_PATH":"/nonexistent-mount"}):
            with self.assertRaises(ValueError): Deployment.from_env()
            with patch.dict(os.environ,{"RAILWAY_VOLUME_MOUNT_PATH":self.tmp.name}):
                self.assertEqual(Deployment.from_env().database,self.path)
            with patch.dict(os.environ,{"RAILWAY_VOLUME_MOUNT_PATH":self.tmp.name,"COMET_ACCESS_KEY":"weak"}):
                with self.assertRaises(ValueError): Deployment.from_env()
    def test_free_provider_cap_and_consent(self):
        store=Store(self.path)
        with patch.dict(os.environ,{"COMET_TRYFLAMA_API_KEY":"tf_sk_test_only","COMET_REMOTE_AI_CONSENT":"false"}):
            with self.assertRaises(ProviderError): TryFlamaProvider(store)
        with patch.dict(os.environ,{"COMET_TRYFLAMA_API_KEY":"tf_sk_test_only","COMET_REMOTE_AI_CONSENT":"true","COMET_TRYFLAMA_MODEL":"qwen3.8-27b","COMET_FREE_AI_DAILY_LIMIT":"1"}):
            model=TryFlamaProvider(store)
            response=MagicMock()
            response.__enter__.return_value.read.return_value=json.dumps({"choices":[{"message":{"content":"{\"ok\":true}"}}]}).encode()
            with patch("urllib.request.build_opener") as opener:
                opener.return_value.open.return_value=response
                self.assertEqual(model.generate("Role","Public example",{"ok":False}),{"ok":True})
                with self.assertRaises(ProviderError): model.generate("Role","Public example",{})
                self.assertEqual(opener.return_value.open.call_count,1)
            self.assertEqual(Store(self.path).model_calls_today("tryflama"),1)
