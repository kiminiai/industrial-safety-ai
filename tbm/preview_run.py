"""Real local-model preview. Writes only tbm runtime data; not a production DB deployment."""
import sys,os
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'backend'))
sys.path.append(str(HERE.parent/'backend'))
import uvicorn
from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from tbm_reference_mvp.service import create_app
from tbm_reference_mvp.integration import compose_service

def factory():
    runtime=HERE/'tests'/'.runtime'/'live-preview';runtime.mkdir(parents=True,exist_ok=True)
    os.environ['TEMP']=os.environ['TMP']=str(runtime)
    main=FastAPI()
    @main.get('/')
    def index():return RedirectResponse('/tbm/')
    return compose_service(main,create_app(db_url='sqlite:///'+str(runtime/'tbm.db'),testing=True))

if __name__=='__main__':
    uvicorn.run(factory(),host='127.0.0.1',port=8057,access_log=False,proxy_headers=False)
