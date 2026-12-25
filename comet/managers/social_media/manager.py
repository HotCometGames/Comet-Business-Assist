"""Manager workflow with durable checkpoints and validation."""
import json
from pydantic import BaseModel, Field
from comet.managers.social_media.research import research

class Idea(BaseModel):
    title:str=Field(min_length=1,max_length=180)
    rationale:str=Field(min_length=1,max_length=600)
    format:str=Field(min_length=1,max_length=100)

class Ideas(BaseModel):
    ideas:list[Idea]=Field(min_length=1,max_length=5)

class Script(BaseModel):
    title:str=Field(min_length=1,max_length=180)
    hook:str=Field(min_length=1,max_length=500)
    script:str=Field(min_length=1,max_length=4000)
    cta:str=Field(min_length=1,max_length=500)
    shots:list[str]=Field(min_length=1,max_length=12)

class SocialMediaManager:
    id="social_media"
    def run(self, store, job, model):
        profile=job["snapshot"]
        result=job["result"]
        if result.get("mode") and result["mode"]!=model.name:
            raise ValueError("Model mode changed; start a new workflow")
        result["mode"]=model.name
        if "research" not in result:
            result["research"]=research(profile)
            store.checkpoint(job["id"],"strategy",result)
        if "ideas" not in result:
            name=profile["name"]
            fallback={"ideas":[
                {"title":f"How {name} works in practice","rationale":"A demonstration can make the offering concrete. Test this hypothesis with audience feedback.","format":"Product walkthrough"},
                {"title":f"Behind the scenes at {name}","rationale":"Show a specific decision or process with verified examples.","format":"Behind the scenes"},
                {"title":"A common problem and how to approach it","rationale":"Test educational content relevant to the stated audience.","format":"Educational short"}]}
            prompt=json.dumps({"business":profile,"research":result["research"],"instruction":"Rank up to 5 original ideas in best-first order based on stated goals. Distinguish hypotheses from evidence."},ensure_ascii=False)
            result["ideas"]=Ideas.model_validate(model.generate("Content strategist",prompt,fallback)).model_dump()["ideas"]
            store.checkpoint(job["id"],"script",result)
        if "script" not in result:
            chosen=result["ideas"][0]
            name=profile["name"]
            fallback={"title":chosen["title"],"hook":"Want to see what goes into this?","script":f"Here's a quick look at {name}. [Describe the specific problem your audience faces.] [Show one real example of your product or work.] [Explain what happened and why it matters.]","cta":"Take a look and tell us what you'd like to see next.","shots":["Record the hook facing the camera.","Capture an authentic product example you have permission to show.","Record the closing line; replace all bracketed placeholders before filming."]}
            prompt=json.dumps({"business":profile,"research":result["research"],"idea":chosen,"instruction":"Write a 30–60 second original script plus recording shot list. Use only supplied business facts; mark unknown details as placeholders."},ensure_ascii=False)
            result["script"]=Script.model_validate(model.generate("Scriptwriter",prompt,fallback)).model_dump()
            store.checkpoint(job["id"],"complete",result)
        store.complete(job["id"],result)
