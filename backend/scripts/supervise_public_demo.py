"""User-authorized logon recovery for the isolated public demo, never the main server."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import socket
import subprocess
import time

import httpx

ORIGIN = 'https://desktop-dvrjegp.tailf0cb1c.ts.net:10000'


def read_config(path):
    data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if data['origin'] != ORIGIN:
        raise ValueError('Unexpected demo origin')
    for key in ('python', 'backend', 'tbm', 'tbm_key_file', 'tailscale', 'storage', 'output'):
        data[key] = Path(data[key]).resolve()
    if data.get('frontend'):
        data['frontend'] = Path(data['frontend']).resolve(strict=True)
        if not (data['frontend']/'index.html').is_file():
            raise ValueError('Built existing frontend required')
    if (not data['python'].is_file() or not data['tailscale'].is_file()
            or not data['tbm_key_file'].is_file()
            or not (data['backend']/'scripts/start_public_demo.py').is_file()
            or not (data['tbm']/'backend/tbm_reference_mvp/service.py').is_file()):
        raise ValueError('Demo dependencies are missing')
    data['output'].mkdir(parents=True, exist_ok=True)
    data['storage'].mkdir(parents=True, exist_ok=True)
    return data


def get_health(port, path='/health'):
    try:
        with httpx.Client(trust_env=False, timeout=4) as client:
            response = client.get(f'http://127.0.0.1:{port}{path}')
            response.raise_for_status()
            value = response.json()
        if port == 8090:
            return value.get('environment') == 'isolated-public-demo' and value.get('login_required') is False
        return value.get('status') == 'ok'
    except (httpx.HTTPError, ValueError):
        return False


def listener_present():
    try:
        with socket.create_connection(('127.0.0.1', 8090), timeout=2):
            return True
    except OSError:
        return False


def recorded_process_alive(pid_file):
    """A stale/reused PID must not justify touching a different process."""
    try:
        pid_file = Path(pid_file)
        pid = int(pid_file.read_text(encoding='ascii').strip())
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        kernel.GetProcessTimes.argtypes = [ctypes.c_void_p, *([ctypes.POINTER(ctypes.c_uint64)]*4)]
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_uint32()
            created, exited, system, user = [ctypes.c_uint64() for _ in range(4)]
            if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != 259:
                return False
            if not kernel.GetProcessTimes(handle, *[ctypes.byref(v) for v in (created, exited, system, user)]):
                return True  # Be conservative: never start over a possibly live owned process.
            created_unix = created.value / 10_000_000 - 11644473600
            return abs(pid_file.stat().st_mtime - created_unix) < 10
        finally:
            kernel.CloseHandle(handle)
    except (OSError, ValueError, AttributeError):
        return False


def enable_public_proxy(config):
    result = subprocess.run([str(config['tailscale']), 'funnel', '--bg', '--https=10000',
        'http://127.0.0.1:8090'], capture_output=True, timeout=20,
        creationflags=subprocess.CREATE_NO_WINDOW)
    return result.returncode == 0


def start_child(config):
    args = [str(config['python']), '-X', 'utf8', '-m', 'scripts.start_public_demo',
        '--root', str(config['storage']), '--origin', config['origin'],
        '--tbm-checkout', str(config['tbm']), '--tbm-key-file', str(config['tbm_key_file'])]
    if config.get('frontend'):
        args += ['--frontend-dir', str(config['frontend'])]
    with (config['output']/'autostart-server.log').open('ab') as log:
        child = subprocess.Popen(args, cwd=config['backend'], env={**os.environ, 'PYTHONUTF8': '1'},
            stdin=subprocess.DEVNULL, stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
    (config['output']/'server.pid').write_text(str(child.pid), encoding='ascii')
    return child


def step(config, state):
    """Readiness timeout alone never kills or restarts a running process."""
    healthy = get_health(8090)
    if healthy:
        if not state.get('proxy_enabled'):
            state['proxy_enabled'] = enable_public_proxy(config)
        return 'serving' if state['proxy_enabled'] else 'waiting_public_proxy'
    if not get_health(8054) or not get_health(8062):
        return 'waiting_models'
    child = state.get('child')
    live = child.poll() is None if child is not None else recorded_process_alive(config['output']/'server.pid')
    if listener_present() or live:
        return 'existing_process_not_ready'
    state['child'] = start_child(config)
    state['launch_count'] = state.get('launch_count', 0) + 1
    state['proxy_enabled'] = False
    return 'starting'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    args = parser.parse_args()
    config = read_config(args.config)
    state = {}
    while True:
        try:
            status = step(config, state)
        except Exception:
            status = 'recovery_error'
        value = {'status': status, 'checked_at_unix': int(time.time()), 'origin': config['origin'],
            'launch_count': state.get('launch_count', 0), 'main_server_modified': False}
        pending = config['output']/'supervisor-status.tmp'
        pending.write_text(json.dumps(value), encoding='utf-8')
        pending.replace(config['output']/'supervisor-status.json')
        time.sleep(20)


if __name__ == '__main__':
    main()
