"""Run the loopback-only Tailscale Serve gateway; never enables public Funnel."""
import argparse
import json
import logging
import os
from pathlib import Path
import uvicorn


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    args = parser.parse_args()
    path = args.config.resolve()
    config = json.loads(path.read_text(encoding='utf-8'))
    port = config.get('gateway_port',8040)
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError('gateway_port must be an unprivileged TCP port.')
    os.environ['TEAM_SERVER_CONFIG'] = str(path)
    trace_logger = logging.getLogger('safemate.team_gateway')
    trace_logger.setLevel(logging.INFO)
    trace_logger.addHandler(logging.StreamHandler())
    trace_logger.propagate = False
    # Trust actual socket peers, never client-supplied X-Forwarded-For.
    uvicorn.run('app.team_gateway:create_app',factory=True,host='127.0.0.1',port=port,
                proxy_headers=False,access_log=False)


if __name__ == '__main__':main()
