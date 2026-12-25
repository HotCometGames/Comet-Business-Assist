import os
from pathlib import Path
import uvicorn

def main():
    # Simple KEY=value configuration, never evaluated as code.
    path=Path(".env")
    if path.exists():
        for line in path.read_text().splitlines():
            line=line.strip()
            if not line or line.startswith("#") or "=" not in line: continue
            key,val=line.split("=",1)
            if key.startswith("COMET_"):
                os.environ.setdefault(key.strip(),val.strip().strip('"').strip("'"))
    from comet.app import create_app
    from comet.core.deployment import Deployment
    config=Deployment.from_env()
    uvicorn.run(create_app(deployment=config), host="0.0.0.0" if config.cloud else "127.0.0.1",port=int(os.getenv("PORT","8000")) if config.cloud else 8000, workers=1, proxy_headers=False)
if __name__=="__main__": main()
