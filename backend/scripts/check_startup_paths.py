"""Read-only bootstrap/parallel-release configuration check. Never starts services."""
import argparse
import json
from pathlib import Path
from scripts.start_team_store import validate_installation_paths


def check(runtime):
    runtime=Path(runtime).resolve()
    errors=[];checks={}
    def read(path):return json.loads(path.read_text(encoding='utf-8-sig'))
    try:
        paths=read(runtime/'runtime-paths.json')
        store=read(runtime/'store.json');team=read(runtime/'team-server.json')
        backend=Path(__file__).resolve().parents[1]
        frontend=(runtime/store['frontend_path']).resolve()
        origin='http://127.0.0.1:'+str(store.get('api_port',8020))
        try:
            validate_installation_paths(backend,frontend,paths,team,origin)
            checks['bootstrap_paths']=True
        except ValueError:
            checks['bootstrap_paths']=False;errors.append('BOOTSTRAP_PATH_MISMATCH')
        checks['bootstrap_frontend_exists']=(frontend/'dist/index.html').is_file()
        if not checks['bootstrap_frontend_exists']:errors.append('BOOTSTRAP_FRONTEND_MISSING')
        continuity=read(runtime/'team-continuity-1119/startup.json')
        checks['continuity_backend']=(Path(continuity['backend']).resolve()==backend and
                                      Path(continuity['router_backend']).resolve()==backend)
        if not checks['continuity_backend']:errors.append('CONTINUITY_BACKEND_MISMATCH')
        gateway=read(Path(continuity['gateway_config']))
        checks['release_api_origin']=gateway['api_origin']==origin
        if not checks['release_api_origin']:errors.append('RELEASE_API_MISMATCH')
        checks['release_frontend_exists']=(Path(gateway['frontend_dist'])/'index.html').is_file()
        if not checks['release_frontend_exists']:errors.append('RELEASE_FRONTEND_MISSING')
        checks['reviewed_topology']=(continuity.get('tbm_port'),continuity.get('router_port'),gateway.get('gateway_port')) in ((8047,8046,8045),(8048,8044,8043),(8049,8050,8043),(8049,8051,8043),(8057,8055,8056),(8057,8059,8058),(8057,8061,8060),(8057,8065,8064),(8057,8067,8066),(8057,8069,8068),(8057,8071,8070),(8072,8073,8070),(8072,8081,8080),(8072,8083,8082),(8084,8085,8082),(8086,8087,8088))
        if continuity.get('router_port') in (8050,8051,8055,8059,8061,8065,8067,8069,8071,8073,8081,8083,8085,8087) and continuity.get('frontend_from_api') is not True:
            checks['reviewed_topology']=False
        if not checks['reviewed_topology']:errors.append('UNREVIEWED_TOPOLOGY')
    except (OSError,ValueError,KeyError,TypeError):errors.append('INVALID_OR_MISSING_CONFIGURATION')
    return {'ready':not errors,'checks':checks,'errors':errors,'services_started':False,'runtime_changed':False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-dir',required=True,type=Path)
    args=parser.parse_args();result=check(args.runtime_dir)
    print(json.dumps(result));return 0 if result['ready'] else 1


if __name__=='__main__':raise SystemExit(main())
