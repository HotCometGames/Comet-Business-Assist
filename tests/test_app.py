import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from comet.app import create_app
from comet.core.engine import Engine
from comet.core.store import Store
from comet.managers.social_media.research import research

PROFILE={"name":"Example Studio","objective":"Increase product discovery","description":"We build educational tools","analytics":[{"title":"Tutorial","views":75,"likes":5},{"title":"Demo","views":100,"likes":8,"retention":60}],"research_notes":"Verified: our tool has a free demo."}
HEADERS={"X-Comet-Local":"1"}

class AppTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/"test.db"
        self.env=patch.dict("os.environ",{"COMET_MODEL":"preview","COMET_ENABLE_RESEARCH":"false","COMET_EMAIL_ENABLED":"false"})
        self.env.start()
        self.app=create_app(self.path,start_worker=False)
        self.client=TestClient(self.app,headers=HEADERS)
    def tearDown(self):
        self.client.close()
        self.env.stop()
        self.temp.cleanup()
    def profile(self,**kwargs):
        res=self.client.post("/api/profiles",json={**PROFILE,**kwargs})
        self.assertEqual(res.status_code,200,res.text)
        return res.json()["id"]
    def job(self,p):
        return self.client.post("/api/jobs",json={"profile_id":p}).json()["id"]
    def test_workflow(self):
        p=self.profile()
        j=self.job(p)
        self.assertEqual(j,self.job(p))
        Engine(self.app.state.store).run_once()
        job=self.client.get("/api/jobs/"+j).json()
        self.assertEqual(job["status"],"awaiting_recording")
        self.assertEqual(job["result"]["mode"],"preview")
        self.assertEqual(job["result"]["research"]["top_videos"][0]["title"],"Demo")
        self.assertTrue(job["result"]["ideas"])
        self.assertTrue(job["result"]["script"]["shots"])
        self.assertEqual(len(self.client.get("/api/outbox").json()),1)
        self.assertEqual(self.client.get("/api/outbox").json()[0]["status"],"pending")
        self.assertEqual(self.client.post("/api/jobs/"+j+"/action",json={"action":"recorded"}).status_code,200)
        self.assertEqual(self.client.get("/api/jobs/"+j).json()["status"],"recorded")
        self.assertEqual(self.client.post("/api/jobs/"+j+"/action",json={"action":"recorded"}).status_code,409)
    def test_persistence_and_recovery(self):
        j=self.job(self.profile())
        self.assertEqual(self.app.state.store.claim()["id"],j)
        store=Store(self.path)
        store.recover()
        self.assertEqual(store.get_job(j)["status"],"queued")
        Engine(store).run_once()
        self.assertEqual(store.get_job(j)["status"],"awaiting_recording")
    def test_schedule(self):
        self.profile(auto_schedule=True)
        Engine(self.app.state.store).run_once()
        self.assertEqual(len(self.client.get("/api/jobs").json()),1)
        Engine(self.app.state.store).run_once()
        self.assertEqual(len(self.client.get("/api/jobs").json()),1)
    def test_local_guard(self):
        self.assertEqual(TestClient(self.app).post("/api/profiles",json=PROFILE).status_code,403)
        self.assertEqual(self.client.post("/api/profiles",json=PROFILE,headers={"Origin":"https://example.com"}).status_code,403)
        self.assertEqual(self.client.get("/api/status").json()["paid_api_enabled"],False)
    def test_invalid_data(self):
        self.assertEqual(self.client.post("/api/profiles",json={**PROFILE,"videos_per_week":99}).status_code,422)
        self.assertEqual(self.client.post("/api/profiles",json={**PROFILE,"competitor_channels":["https://example.com"]}).status_code,422)
    def test_research_failure_explicit(self):
        r=research({"analytics":[],"competitor_channels":["UC"+"a"*22]})
        self.assertEqual(r["competitor_posts"],[])
        self.assertTrue(r["warnings"])
    def test_dashboard(self):
        self.assertIn("Comet Business Assist",self.client.get("/").text)
        self.assertEqual(self.client.get("/app.js").status_code,200)
    def test_resume_checkpoints(self):
        j=self.job(self.profile())
        self.app.state.store.claim()
        researched={"notes":"Persisted evidence","warnings":[],"top_videos":[],"competitor_posts":[]}
        self.app.state.store.checkpoint(j,"strategy",{"research":researched})
        self.app.state.store.recover()
        Engine(self.app.state.store).run_once()
        self.assertEqual(self.app.state.store.get_job(j)["result"]["research"],researched)

if __name__=="__main__": unittest.main()
