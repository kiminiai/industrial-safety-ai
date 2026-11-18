"""Compare the running API and served UI with clean local release checkouts (GET only)."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import httpx

from app.release import checkout_commit
from app.team_gateway import frontend_build_id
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


def compare_existing(client, expected_backend, dist, expected_build):
    """Backend-only rollout: compare the already served files without building a UI."""
    if not re.fullmatch(r'[0-9a-f]{64}', expected_build or ''):
        raise ValueError('Supply the frontend fingerprint recorded before the backend restart.')
    if frontend_build_id(dist) != expected_build:
        raise ValueError('Frontend files changed before release inspection.')
    report = compare(client, expected_backend, dist)
    response = client.get('/service-release')
    response.raise_for_status()
    release = response.json()
    gateway_matches = (release.get('ready') is True
        and release.get('gateway_commit') == expected_backend
        and release.get('running_backend_commit') == expected_backend
        and release.get('frontend_matches_startup') is True
        and release.get('frontend_build_id') == expected_build)
    unchanged = frontend_build_id(dist) == expected_build
    report.update(ready=report['ready'] and gateway_matches and unchanged,
                  gateway_matches_backend=gateway_matches, frontend_unchanged=unchanged,
                  expected_frontend_build=expected_build,
                  frontend_reference='existing_served_assets', frontend_source_commit_inferred=False)
    return report


def release_reference(backend, head, expected):
    """Pin a deployed commit only when the clean checkout differs by Markdown docs.

    A caller must choose the full commit explicitly; never trust the server's SHA
    as its own expected value or silently accept an older runtime revision.
    """
    if not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', expected):
        raise ValueError('Expected backend must be a full commit SHA.')
    def git(*args):
        return subprocess.run(
            ['git', '--no-optional-locks', '-C', str(backend), *args],
            capture_output=True, text=True, encoding='utf-8', errors='strict', timeout=8, check=True,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        ).stdout
    if git('rev-parse', '--verify', expected + '^{commit}').strip() != expected:
        raise ValueError('Expected backend commit is not available locally.')
    git('merge-base', '--is-ancestor', expected, head)
    paths = git('diff', '--name-only', '--no-renames', '-z', expected, head, '--').split('\0')
    paths = [path for path in paths if path]
    if any(not path.startswith('backend/docs/') or not path.endswith('.md') for path in paths):
        raise ValueError('Non-documentation changes require deployment before inspection.')
    return {'checkout_commit': head, 'expected_backend': expected,
            'documentation_only_changes': paths}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', required=True, help='Team Tailscale HTTPS origin')
    reference = parser.add_mutually_exclusive_group(required=True)
    reference.add_argument('--frontend', type=Path, help='Approved frontend checkout with npm dependencies installed')
    reference.add_argument('--served-dist', type=Path, help='Existing frontend build; never builds or edits the frontend')
    parser.add_argument('--expected-build', help='Frontend fingerprint captured before a backend-only rollout')
    parser.add_argument('--expected-backend', help='Full deployed commit SHA; only later backend/docs/*.md changes are allowed')
    args = parser.parse_args(argv)
    if args.expected_backend and not args.served_dist:
        parser.error('--expected-backend requires --served-dist')
    try:
        backend = Path(__file__).resolve().parents[1]
        if args.served_dist:
            back_head = checkout_commit(backend)
            if not back_head:
                raise ValueError('A clean backend checkout is required.')
            baseline = (release_reference(backend, back_head, args.expected_backend)
                        if args.expected_backend else
                        {'checkout_commit': back_head, 'expected_backend': back_head,
                         'documentation_only_changes': []})
        connection = diagnose(args.url)
        if not connection['ready']:
            print(json.dumps(connection, ensure_ascii=False))
            return 2
        if args.served_dist:
            with httpx.Client(base_url=args.url.rstrip('/'), trust_env=False, follow_redirects=False, timeout=12) as client:
                report = compare_existing(client, baseline['expected_backend'], args.served_dist.resolve(strict=True), args.expected_build)
            if checkout_commit(backend) != back_head:
                raise ValueError('Backend checkout changed during release inspection.')
            report.update(baseline)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report['ready'] else 2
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
