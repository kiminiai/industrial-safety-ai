"""Offline by default. --send-synthetic sends only fixed content-free trace spans."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx
from app import private_tracing as tracing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--send-synthetic', action='store_true')
    args = parser.parse_args()
    offline = []
    if args.send_synthetic:
        tracing.configure_from_env()
        if not tracing.status()['enabled']:
            print(json.dumps({'state': 'not_configured', 'external_requests': 0}))
            return 2
    else:
        def receive(request):
            offline.append({'method':request.method, 'body':json.loads(request.content)})
            return httpx.Response(200, json={})
        tracing._recorder = tracing.Recorder(tracing.LangSmithTransport(
            tracing.Settings('synthetic-offline-key-0000001'), transport=httpx.MockTransport(receive)))
    try:
        @tracing.trace_stage('model.chat')
        def child(): pass
        @tracing.trace_stage('assessment.generate')
        def root(): child()
        root()
        recorder = tracing._recorder
        complete = recorder.flush(timeout=6)
        result = {'mode':'synthetic_cloud' if args.send_synthetic else 'offline_mock',
                  'completed':complete, 'sent':recorder.sent, 'failed':recorder.failed,
                  'dropped':recorder.dropped, 'content_exported':False,
                  'external_requests':recorder.sent+recorder.failed if args.send_synthetic else 0}
        print(json.dumps(result))
        return 0 if complete and recorder.sent == 4 and recorder.failed == 0 else 3
    finally:
        tracing.shutdown()


if __name__ == '__main__':
    raise SystemExit(main())
