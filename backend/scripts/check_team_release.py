"""Compare the running API and served UI with clean local release checkouts (GET only)."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

import httpx

from app.release import checkout_commit
from scripts.check_team_access import diagnose


def matches_file(client, url, file):
    expected_size = file.stat().st_size
    with file.open('rb') as stream:
        expected = hashlib.file_digest(stream, 'sha256').digest()
    digest = hashlib.sha256()
    length = 0
    with client.stream('GET', url) as response:
        if response.status_code != 200:
            return False
        for data in response.iter_bytes():
            length += len(data)
            if length > expected_size:
                return False
            digest.update(data)
    return length == expected_size and digest.digest() == expected


def compare(client, expected_backend, dist):
    caps_response = client.get('/api/v1/capabilities')
    caps_response.raise_for_status()
    caps = caps_response.json()
    frontend_files = sorted(p for p in dist.rglob('*') if p.is_file())
    if not (dist/'index.html').is_file() or not any(p.suffix == '.js' for p in frontend_files):
        raise ValueError('Incomplete reference frontend build.')
    mismatches = []
    for path in frontend_files:
        relative = path.relative_to(dist).as_posix()
        if not matches_file(client, '/' if relative == 'index.html' else '/' + relative, path):
            mismatches.append(relative)
    actual = caps.get('backend_commit')
    adaptation = caps.get('tbm_preparation', {}).get('request_adaptation') is True
    return {'ready': bool(expected_backend and actual == expected_backend and adaptation and not mismatches),
            'expected_backend':expected_backend, 'running_backend':actual,
            'tbm_request_adaptation':adaptation, 'frontend_files_checked':len(frontend_files),
            'frontend_mismatches':mismatches, 'database_writes_requested':False,
            'browser_workflow_tested':False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', required=True, help='Team Tailscale HTTPS origin')
    parser.add_argument('--frontend', required=True, type=Path, help='Approved frontend checkout with npm dependencies installed')
    args = parser.parse_args(argv)
    try:
        connection = diagnose(args.url)
        if not connection['ready']:
            print(json.dumps(connection, ensure_ascii=False))
            return 2
        backend = Path(__file__).resolve().parents[1]
        frontend = args.frontend.resolve(strict=True)
        back_head, front_head = checkout_commit(backend), checkout_commit(frontend)
        if not back_head or not front_head:
            raise ValueError('A clean Git checkout is required to compare with a specific commit.')
        node = shutil.which('node')
        vite = frontend / 'node_modules/vite/bin/vite.js'
        if not node or not vite.is_file():
            raise ValueError('Install the frontend dependencies with npm ci.')
        with tempfile.TemporaryDirectory(prefix='safemate-ui-build-') as scratch:
            dist = Path(scratch) / 'dist'
            subprocess.run([node, str(vite), 'build', '--outDir', str(dist)], cwd=frontend,
                           stdout=subprocess.DEVNULL, check=True, timeout=180)
            with httpx.Client(base_url=args.url.rstrip('/'), trust_env=False, follow_redirects=False, timeout=12) as client:
                report = compare(client, back_head, dist)
            if checkout_commit(frontend) != front_head or checkout_commit(backend) != back_head:
                raise ValueError('Checkout changed during release inspection.')
        report['expected_frontend'] = front_head
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report['ready'] else 2
    except (ValueError, KeyError, OSError, httpx.HTTPError, subprocess.SubprocessError) as exc:
        print(json.dumps({'ready':False,'error':type(exc).__name__,'database_writes_requested':False}))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
