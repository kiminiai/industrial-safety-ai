"""Create an isolated, disposable MySQL stack; never use the application's DB.

Requires Docker Compose. Generates fresh credentials and a unique project name;
only that project is removed afterward. No enterprise data or bind mounts.
"""
from pathlib import Path
import os
import secrets
import shutil
import subprocess


def main():
    docker = shutil.which('docker')
    if docker is None:
        print('MySQL tests NOT RUN: Docker is unavailable.')
        return 2
    root = Path(__file__).resolve().parents[1]
    project = 'risk_backend_test_' + secrets.token_hex(6)
    env = dict(os.environ)
    env['RISK_TEST_PASSWORD'] = secrets.token_hex(24)
    env['RISK_TEST_ROOT_PASSWORD'] = secrets.token_hex(24)
    # Explicit file/project avoid using a developer's unrelated Compose stack.
    command = [docker, 'compose', '--project-name', project,
               '--file', str(root / 'compose.mysql-test.yaml')]
    status = 2
    try:
        result = subprocess.run(command + ['up', '--build', '--abort-on-container-exit',
            '--exit-code-from', 'tests'], cwd=root, env=env, check=False, timeout=1200)
        status = result.returncode
    except (OSError, subprocess.TimeoutExpired, KeyboardInterrupt):
        print('MySQL test execution interrupted or unavailable; not a passing result.')
    finally:
        try:
            cleanup = subprocess.run(command + ['down', '--volumes', '--remove-orphans'],
                                     cwd=root, env=env, check=False, timeout=120)
            if cleanup.returncode != 0:
                print('Test stack cleanup failed; remove only project ' + project)
                status = status or 2
        except (OSError, subprocess.TimeoutExpired, KeyboardInterrupt):
            print('Test stack cleanup incomplete; remove only project ' + project)
            status = status or 2
    return status


if __name__ == '__main__':
    raise SystemExit(main())
