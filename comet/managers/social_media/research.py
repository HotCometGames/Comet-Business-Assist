"""Research from supplied notes, manually imported analytics, and opt-in public YouTube feeds."""
import os
import re
import urllib.request
import xml.etree.ElementTree as ET

CHANNEL=re.compile(r"^UC[A-Za-z0-9_-]{22}$")
NS={"a":"http://www.w3.org/2005/Atom","yt":"http://www.youtube.com/xml/schemas/2015"}

def youtube_feed(channel):
    if not CHANNEL.fullmatch(channel):
        raise ValueError("Invalid YouTube channel ID")
    url="https://www.youtube.com/feeds/videos.xml?channel_id="+channel
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs): return None
    req=urllib.request.Request(url,headers={"User-Agent":"CometBusinessAssist/0.1 (public feed reader)"})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=12) as response:
        data=response.read(300_001)
    if len(data)>300_000 or b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("Invalid feed")
    root=ET.fromstring(data)
    return [{"title":entry.findtext("a:title","",NS)[:250],"url":"https://www.youtube.com/watch?v="+vid,"source":"public YouTube feed"} for entry in root.findall("a:entry",NS)[:8] if (vid:=entry.findtext("yt:videoId","",NS)) and re.fullmatch(r"[A-Za-z0-9_-]{11}",vid)]

def research(profile):
    rows=profile.get("analytics",[])
    ranked=sorted(rows,key=lambda r:r["views"],reverse=True)[:5]
    sources=[]
    warnings=[]
    if os.getenv("COMET_ENABLE_RESEARCH","false").lower()=="true":
        for channel in profile.get("competitor_channels",[])[:5]:
            try: sources.extend(youtube_feed(channel))
            except Exception as exc: warnings.append(f"Feed unavailable for {channel}: {type(exc).__name__}")
    elif profile.get("competitor_channels"):
        warnings.append("Live public feeds disabled; set COMET_ENABLE_RESEARCH=true to enable")
    if not ranked: warnings.append("No historical analytics supplied")
    if not sources: warnings.append("No live competitor evidence available; ideas are hypotheses, not verified trends")
    return {"notes":profile.get("research_notes",""),"top_videos":ranked,"competitor_posts":sources,"warnings":warnings}
