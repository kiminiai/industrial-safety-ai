"""Standard-library-only, read-only team-PC connectivity diagnosis. No private key needed."""
import argparse
import json
import socket
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, HTTPSHandler, build_opener, Request


def diagnose(origin, *, resolver=None, opener=None):
    parsed=urlsplit(origin)
    if (parsed.scheme!='https' or not (parsed.hostname or '').endswith('.ts.net')
            or parsed.port not in (None,443) or parsed.username or parsed.password
            or parsed.path not in ('','/') or parsed.query or parsed.fragment):
        raise ValueError('Use only the HTTPS Tailscale root address.')
    result={'stage':'dns','ready':False,'database_writes_requested':False,
            'browser_workflow_tested':False}
    try:
        (resolver or socket.getaddrinfo)(parsed.hostname,443,type=socket.SOCK_STREAM)
    except socket.gaierror:
        return dict(result,code='DNS_LOOKUP_FAILED',next_step='Enable Use Tailscale DNS on this PC, then retry.')
    result['stage']='https'
    if opener is None:
        # Respect TLS verification, avoid environment proxies and never follow redirects.
        from urllib.request import HTTPRedirectHandler
        class NoRedirect(HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs):return None
        opener=build_opener(ProxyHandler({}),HTTPSHandler(context=ssl.create_default_context()),NoRedirect()).open
    try:
        with opener(Request(origin.rstrip('/')+'/ready',headers={'Accept':'application/json'}),timeout=8) as response:
            payload=response.read(4097)
            if len(payload)>4096: return dict(result,code='INVALID_RESPONSE')
            data=json.loads(payload)
            if not isinstance(data,dict) or data.get('status')!='ready':
                return dict(result,code='SERVER_NOT_READY')
        return dict(result,stage='ready',ready=True,code='CONNECTED',next_step='Open the same URL in your browser.')
    except HTTPError as exc:
        code={401:'AUTH_REQUIRED',403:'TEAM_ACCESS_DENIED',502:'API_UNAVAILABLE',503:'SERVER_NOT_READY'}.get(exc.code,'HTTP_ERROR')
        return dict(result,code=code,http_status=exc.code,next_step='Share this result with the server operator.')
    except (URLError,OSError) as exc:
        reason=getattr(exc,'reason',exc)
        code='TLS_VERIFICATION_FAILED' if isinstance(reason,ssl.SSLError) else 'CONNECTION_FAILED'
        return dict(result,code=code,next_step='Check Tailscale is connected to the invited network; share this result.')
    except (ValueError,UnicodeError):
        return dict(result,code='INVALID_RESPONSE')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url',required=True)
    args=parser.parse_args(argv)
    try:result=diagnose(args.url)
    except (ValueError,TypeError):result={'ready':False,'code':'INVALID_URL'}
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result['ready'] else 2


if __name__=='__main__':raise SystemExit(main())
