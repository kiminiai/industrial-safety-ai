"""Switch only to an already healthy registered worker; never stop any server."""
import argparse
import json
from pathlib import Path
from app.public_gateway import read_registry
from scripts.supervise_public_gateway import healthy

def switch(path,release):
    path=Path(path);value=read_registry(path)
    if release not in value['releases']:raise ValueError('Prepare and register the release before switching')
    if not healthy(value['releases'][release]['url']):raise ValueError('New worker is not healthy; current release preserved')
    value['active']=release
    pending=path.with_suffix('.next.json');pending.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');pending.replace(path)
    return value

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--registry',type=Path,required=True);parser.add_argument('--release',required=True);args=parser.parse_args()
    switch(args.registry,args.release);print('Healthy public release selected; old workers retained')

if __name__=='__main__':main()
