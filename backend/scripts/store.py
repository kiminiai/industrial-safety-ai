"""Start or check a single-PC SafeMate development and pilot installation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager

import httpx
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError

from app.db import Database
from scripts.check_integration import inspect_team_stack
from scripts.store_demo import prepare, sample

BACKEND = Path(__file__).resolve().parents[1]
LOOPBACK = '127.0.0.1'


def initialize_config(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    private_path = path.parent / 'private-config.json'
    if path.resolve() == private_path.resolve():
        raise ValueError('--config에는 store.json 경로를 지정하세요.')
    template = json.loads((BACKEND / 'docs/store.example.json').read_text(encoding='utf-8'))
    private = {'api_key': secrets.token_urlsafe(32),
               'mysql_password': os.environ.get('MYSQL_PASSWORD') or secrets.token_urlsafe(32)}
    for target, value in ((private_path, private), (path, template)):
        try:
            fd = os.open(target, os.O_EXCL | os.O_CREAT | os.O_WRONLY, 0o600)
        except FileExistsError:
            continue
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump(value, stream, ensure_ascii=False, indent=2)
        except OSError:
            target.unlink(missing_ok=True)
            raise
    Settings(path)
    print('매장 설정 파일 준비 완료. DB와 모델을 준비한 뒤 prepare-demo를 실행하세요.')


class Settings:
    def __init__(self, config_path):
        self.folder = config_path.resolve().parent
        config = json.loads(config_path.read_text(encoding='utf-8-sig'))
        secrets = json.loads((self.folder / 'private-config.json').read_text(encoding='utf-8-sig'))
        self.key = secrets['api_key']
        if not re.fullmatch(r'[!-~]{32,}', self.key):
            raise ValueError('private-config.json의 API 키 형식을 확인하세요.')
        self.llm_backend = config.get('llm_backend', 'ollama')
        if self.llm_backend not in ('ollama', 'openai'):
            raise ValueError('llm_backend에는 ollama 또는 openai를 지정하세요.')
        self.ports = {name: config.get(name + '_port', default) for name, default in
                      [('mysql', 3306), ('llm', config.get('ollama_port', 11434)), ('api', 8020), ('ui', 5196)]}
        if (any(type(p) is not int or not 1 <= p <= 65535 for p in self.ports.values())
                or len(set(self.ports.values())) != len(self.ports)):
            raise ValueError('MySQL·모델·API·화면에는 서로 다른 포트 번호가 필요합니다.')
        self.db_name = config['mysql_database']
        self.db_url = URL.create('mysql+pymysql', username=config['mysql_user'],
                                 password=secrets['mysql_password'], host=LOOPBACK,
                                 port=self.ports['mysql'], database=self.db_name, query={'charset': 'utf8mb4'})
        self.frontend = (self.folder / config['frontend_path']).resolve()
        self.model = config.get('llm_model', config.get('ollama_model'))
        if not isinstance(self.model, str) or not self.model.strip():
            raise ValueError('실제 설치된 llm_model 또는 ollama_model 이름을 지정하세요.')
        max_tokens = config.get('model_max_tokens', 1800 if self.llm_backend == 'ollama' else 600)
        if type(max_tokens) is not int or not 1 <= max_tokens <= 4096:
            raise ValueError('model_max_tokens는 1~4096 사이 정수여야 합니다.')
        self.mode = config['data_mode']
        if self.mode not in ('synthetic', 'prepared'):
            raise ValueError('data_mode에 synthetic 또는 prepared를 지정하세요.')
        if self.mode == 'synthetic':
            self.corpus = self.folder / 'synthetic.jsonl'
            self.source = sample()[0]['sha256']
        else:
            self.corpus = (self.folder / config['corpus_path']).resolve()
            self.source = config['source_sha256']
        self.api_env = {
            'DATABASE_URL': self.db_url.render_as_string(hide_password=False),
            'BACKEND_API_KEY': self.key, 'SEARCH_BACKEND': 'e5', 'BM25_MODE': 'B',
            'BM25_DATA_PATH': str(self.corpus), 'BM25_SOURCE_SHA256': self.source,
            'ANALYSIS_REPO_PATH': str((self.folder / config['analysis_path']).resolve()),
            'E5_MODEL_PATH': str((self.folder / config['e5_model_path']).resolve()),
            'E5_CACHE_PATH': str(self.folder / 'e5-cache'),
            'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1',
            'LOCAL_LLM_BASE_URL': self.url('llm') + '/v1', 'LOCAL_LLM_MODEL': self.model,
            'LOCAL_MODEL_EGRESS_REVIEWED': '1',
            'LOCAL_LLM_STRUCTURED_SCHEMA': '1' if self.llm_backend == 'ollama' else '0',
            'MODEL_TIMEOUT_SECONDS': '180', 'MODEL_MAX_TOKENS': str(max_tokens),
            'ASSESSMENT_EXCEL_EXPORT_ENABLED': '1', 'ASSESSMENT_CSV_EXPORT_ENABLED': '1',
            'TBM_PREPARATION_ENABLED': '1', 'TBM_PPTX_EXPORT_ENABLED': '1',
            'CORS_ORIGINS': self.url('ui'), 'PYTHONUTF8': '1', 'PYTHONPATH': '',
        }

    def url(self, component):
        if component == 'ollama': component = 'llm'  # Existing private configurations remain valid.
        return f'http://{LOOPBACK}:{self.ports[component]}'


def check_dependencies(cfg):
    db = Database(cfg.db_url)
    try:
        db.check_ready(deep=True)
    finally:
        db.close()
    with httpx.Client(trust_env=False, timeout=5) as client:
        path = '/api/tags' if cfg.llm_backend == 'ollama' else '/v1/models'
        response = client.get(cfg.url('llm') + path)
        response.raise_for_status()
        data = response.json()
        field, key = ('models', 'name') if cfg.llm_backend == 'ollama' else ('data', 'id')
        if not isinstance(data, dict) or not isinstance(data.get(field), list):
            raise ValueError('로컬 모델 목록 응답 형식을 확인하세요.')
        models = {item[key] for item in data[field] if isinstance(item, dict) and isinstance(item.get(key), str)}
    accepted = {cfg.model, cfg.model + ':latest'} if cfg.llm_backend == 'ollama' else {cfg.model}
    if not accepted.intersection(models):
        raise ValueError('설정한 모델이 로컬 모델 서버 목록에 없습니다. 모델 이름과 서버를 확인하세요.')


def check_running(cfg):
    check_dependencies(cfg)
    with httpx.Client(base_url=cfg.url('api'), trust_env=False, timeout=5) as api, \
         httpx.Client(base_url=cfg.url('ui'), trust_env=False, timeout=5) as ui:
        report = inspect_team_stack(api, ui, cfg.key)
        caps = api.get('/api/v1/capabilities', headers={'X-Project-Key': cfg.key})
        caps.raise_for_status()
        search = caps.json().get('search', {})
        with cfg.corpus.open('rb') as stream:
            corpus_digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        if search.get('source_sha256') != cfg.source or search.get('corpus_sha256') != corpus_digest:
            raise ValueError('현재 API의 검색 원본 또는 색인 입력 파일이 매장 설정과 다릅니다.')
        if not report['ready']:
            missing = ', '.join(name for name, state in report['checks'].items() if state != 'ok')
            raise ValueError('연결 확인이 필요한 항목: ' + missing)
        home = ui.get('/')
        if home.status_code != 200 or 'id="root"' not in home.text:
            raise ValueError('매장 화면의 첫 페이지를 확인할 수 없습니다.')
    print('MySQL, 로컬 모델, E5 검색 원본, 웹 화면과 API 연결 확인 완료.', flush=True)


def wait_ready(client, url, process, name, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f'{name}가 준비되기 전에 종료되었습니다. 매장 설정 폴더의 로그를 확인하세요.')
        try:
            reply = client.get(url)
            if reply.is_success and reply.json().get('status') == 'ready':
                return
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(.3)
    raise RuntimeError(f'{name} 준비 시간이 초과되었습니다. 매장 설정 폴더의 로그를 확인하세요.')


def stop_child(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


@contextmanager
def running_stack(cfg):
    node = shutil.which('node')
    vite = cfg.frontend / 'node_modules/vite/bin/vite.js'
    if not node or not vite.is_file():
        raise ValueError('Node 설치와 프론트 폴더의 npm ci를 먼저 완료하세요.')
    if not cfg.corpus.is_file():
        raise ValueError('검색 자료가 없습니다. 시연용은 prepare-demo, 기존 자료는 corpus_path를 확인하세요.')
    for role in ('api', 'ui'):
        with socket.socket() as sock:
            if sock.connect_ex((LOOPBACK, cfg.ports[role])) == 0:
                raise ValueError(f'{role} 포트가 사용 중입니다. 기존 매장 환경은 check로 확인하세요.')
    check_dependencies(cfg)
    subprocess.run([node, str(vite), 'build'], cwd=cfg.frontend, check=True)
    with ExitStack() as stack:
        def start(name, args, folder, env):
            log = stack.enter_context((cfg.folder / (name + '.log')).open('ab'))
            child = subprocess.Popen(args, cwd=folder, env={**os.environ, **env},
                                     stdout=log, stderr=log,
                                     creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            stack.callback(stop_child, child)
            return child

        client = stack.enter_context(httpx.Client(trust_env=False, timeout=2))
        api = start('store-api', [sys.executable, '-m', 'uvicorn', 'app.main:create_app', '--factory',
                    '--host', LOOPBACK, '--port', str(cfg.ports['api']), '--no-access-log'], BACKEND, cfg.api_env)
        wait_ready(client, cfg.url('api') + '/ready', api, 'API', 180)
        ui = start('store-ui', [node, str(vite), 'preview', '--host', LOOPBACK,
                   '--port', str(cfg.ports['ui']), '--strictPort'], cfg.frontend,
                   {'BACKEND_URL': cfg.url('api'), 'BACKEND_API_KEY': cfg.key})
        wait_ready(client, cfg.url('ui') + '/ready', ui, '화면', 30)
        check_running(cfg)
        yield api, ui


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['init-config', 'prepare-demo', 'start', 'check'])
    parser.add_argument('--config', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == 'init-config':
            initialize_config(args.config)
            return 0
        cfg = Settings(args.config)
        if args.action == 'prepare-demo':
            if cfg.mode != 'synthetic' or not (cfg.db_name == 'safemate_demo' or cfg.db_name.startswith('risk_test_')):
                raise ValueError('합성 준비는 safemate_demo 또는 risk_test_ 전용 DB에서 실행하세요.')
            db = Database(cfg.db_url)
            try:
                result = prepare(db, cfg.folder)
            finally:
                db.close()
            print(f"합성 자료 준비 완료 · 추가 {result['inserted']}건, 기존 {result['skipped']}건")
        elif args.action == 'check':
            check_running(cfg)
        else:
            with running_stack(cfg) as (api, ui):
                print('매장 화면 ' + cfg.url('ui') + ' · 종료는 Ctrl+C', flush=True)
                while api.poll() is None and ui.poll() is None:
                    time.sleep(.5)
                raise RuntimeError('실행 중인 구성요소가 종료되었습니다. 해당 로그를 확인하세요.')
    except KeyboardInterrupt:
        return 0
    except (OSError, httpx.HTTPError, SQLAlchemyError, subprocess.SubprocessError) as exc:
        print(f'실행 실패 ({type(exc).__name__}). 설정 파일, MySQL·Ollama 실행 상태와 로그를 확인하세요.', file=sys.stderr)
        return 2
    except (ValueError, RuntimeError, KeyError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
