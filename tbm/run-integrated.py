"""Run TBM under /tbm using the separately deployed main gateway, read-only."""
import argparse
import json
import os
from pathlib import Path
import sys

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--backend',required=True,type=Path)
p.add_argument('--team-config',required=True,type=Path)
p.add_argument('--private-config',required=True,type=Path)
p.add_argument('--model-key-file',required=True,type=Path)
p.add_argument('--port',type=int,default=8040,choices=(8040,8041,8047,8048,8049,8057,8072,8084,8086))
a=p.parse_args()
here=Path(__file__).resolve().parent
backend=a.backend.resolve(strict=True)
for file in (a.team_config,a.private_config,a.model_key_file):file.resolve(strict=True)
sys.path.insert(0,str(backend))
sys.path.insert(0,str(here/'backend'))
os.environ.update(TEAM_SERVER_CONFIG=str(a.team_config.resolve()),
 TBM_MVP_PRIVATE_CONFIG=str(a.private_config.resolve()),
 TBM_MVP_MODEL_KEY_FILE=str(a.model_key_file.resolve()),
 TBM_MVP_CORPUS=str(here/'data/knowledge/corpus.json'),
 TBM_MVP_DB_NAME='tbm_reference_mvp_1116',TBM_MVP_PORT='8051',
 TBM_MVP_MODEL_ENDPOINT='http://127.0.0.1:8054/v1/chat/completions',
 TBM_MVP_MODEL_ALIAS='tbm-qwen7b-q4km')
from app import team_gateway
if Path(team_gateway.__file__).resolve()!=backend/'app/team_gateway.py':
 raise RuntimeError('Must import the deployed main backend, never the TBM checkout copy')
import uvicorn
uvicorn.run('tbm_reference_mvp.integration:factory',factory=True,host='127.0.0.1',port=a.port,proxy_headers=False,access_log=False)
