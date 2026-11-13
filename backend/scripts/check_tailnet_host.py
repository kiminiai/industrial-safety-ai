"""Read-only host checks; never change Tailscale access or print account/device data."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from urllib.parse import urlsplit

CHECKS = ('tailnet_running', 'tailnet_incoming', 'tailnet_host_identity',
          'tailnet_https_mapping', 'tailnet_private_serve')


def read_cli(arguments):
    executable = shutil.which('tailscale')
    if not executable and os.name == 'nt':
        candidate = Path(os.environ.get('ProgramFiles', 'C:/Program Files'))/'Tailscale/tailscale.exe'
        if candidate.is_file():
            executable = str(candidate)
    if not executable:
        raise OSError('Tailscale CLI unavailable')
    result = subprocess.run([executable, *arguments], capture_output=True, timeout=10,
                            check=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if len(result.stdout) > 1024 * 1024:
        raise ValueError('Oversized CLI response')
    value = json.loads(result.stdout)
    if not isinstance(value, dict):
        raise ValueError('Invalid CLI response')
    return value


def inspect_host(origin, gateway_port, *, reader=None):
    parsed = urlsplit(origin)
    if (parsed.scheme != 'https' or not (parsed.hostname or '').endswith('.ts.net')
            or parsed.port not in (None, 443) or parsed.username or parsed.password
            or parsed.path not in ('', '/') or parsed.query or parsed.fragment
            or type(gateway_port) is not int or not 1024 <= gateway_port <= 65535):
        raise ValueError('Use the configured private HTTPS origin and gateway port')
    read = reader or read_cli
    checks = dict.fromkeys(CHECKS, 'unavailable')
    try:
        status = read(['status', '--json'])
        checks['tailnet_running'] = 'ok' if status.get('BackendState') == 'Running' else 'not_running'
        dns = status.get('Self', {}).get('DNSName')
        checks['tailnet_host_identity'] = ('ok' if isinstance(dns, str)
            and dns.rstrip('.').lower() == parsed.hostname else 'mismatch')
    except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
        pass
    try:
        shields = read(['debug', 'prefs']).get('ShieldsUp')
        checks['tailnet_incoming'] = ('ok' if shields is False else
                                      'blocked' if shields is True else 'unavailable')
    except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
        pass
    try:
        serve = read(['serve', 'status', '--json'])
        endpoint = serve.get('Web', {}).get(parsed.hostname + ':443', {})
        proxy = endpoint.get('Handlers', {}).get('/', {}).get('Proxy')
        tcp = serve.get('TCP', {}).get('443', {})
        checks['tailnet_https_mapping'] = ('ok' if tcp.get('HTTPS') is True
            and proxy == f'http://127.0.0.1:{gateway_port}' else 'mismatch')
        funnel = serve.get('AllowFunnel', {})
        if isinstance(funnel, dict) and all(type(v) is bool for v in funnel.values()):
            checks['tailnet_private_serve'] = 'public_enabled' if any(funnel.values()) else 'ok'
    except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
        pass
    return checks
