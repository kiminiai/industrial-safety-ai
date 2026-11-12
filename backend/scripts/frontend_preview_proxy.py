"""Loopback-only, read-only frontend preview relay. Python standard library only; no API key."""
import argparse,json,re,ssl
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,ProxyHandler,HTTPSHandler,HTTPRedirectHandler
from urllib.error import HTTPError,URLError

MAX_REQUEST=1024*1024
MAX_RESPONSE=32*1024*1024
READ_POSTS={'/api/v1/search/candidates','/api/v1/search/risk-candidates','/api/v1/search/clarify','/api/v1/search/refine','/api/v1/assessment-checks'}
HEADERS={'content-type','content-disposition','x-request-id','x-team-request-id','retry-after','x-tbm-template','x-tbm-version'}

def origin(value):
    p=urlsplit(value)
    if (p.scheme!='https' or not (p.hostname or '').endswith('.ts.net') or p.port not in (None,443)
            or p.username or p.password or p.path not in ('','/') or p.query or p.fragment):
        raise ValueError('Use the exact HTTPS Tailscale root address.')
    return value.rstrip('/')

def permitted(method,path):
    if method in ('GET','HEAD'):
        return path in ('/health','/ready') or path.startswith('/api/v1/')
    return method=='POST' and (path in READ_POSTS or re.fullmatch(r'/api/v1/drafts/[A-Za-z0-9_.:-]+/assessment-preview',path) is not None)

def relay(upstream,method,target,headers,payload,*,opener=None):
    p=urlsplit(target)
    if p.scheme or p.netloc or not target.startswith('/') or target.startswith('//') or any(x in target for x in ('\r','\n','\\')):
        return 400,{},b'{"error":{"code":"INVALID_PREVIEW_PATH"}}'
    if not permitted(method,p.path):
        return 403,{},json.dumps({'error':{'code':'PREVIEW_READ_ONLY','message':'UI 미리보기에서는 생성·저장을 실행하지 않습니다. 실제 기능 시험은 팀 테스트 주소에서 진행하세요.'}},ensure_ascii=False).encode()
    if len(payload)>MAX_REQUEST:return 413,{},b'{}'
    if opener is None:
        class NoRedirect(HTTPRedirectHandler):
            def redirect_request(self,*a,**k):return None
        opener=build_opener(ProxyHandler({}),HTTPSHandler(context=ssl.create_default_context()),NoRedirect()).open
    safe={'Accept':headers.get('Accept','application/json'),'Origin':upstream}
    if 'Content-Type' in headers:safe['Content-Type']=headers['Content-Type']
    req=Request(upstream+target,data=payload if method=='POST' else None,headers=safe,method=method)
    try:
        with opener(req,timeout=30) as response:
            body=response.read(MAX_RESPONSE+1)
            if len(body)>MAX_RESPONSE:return 502,{},b'{"error":{"code":"PREVIEW_RESPONSE_TOO_LARGE"}}'
            return response.status,{k:v for k,v in response.headers.items() if k.lower() in HEADERS},body
    except HTTPError as exc:
        # Never echo upstream HTML, credentials or request URLs.
        return exc.code,{},json.dumps({'error':{'code':'PREVIEW_UPSTREAM_ERROR','message':'Tailscale 로그인·팀원 승인·서버 실행 상태를 확인하세요.'}},ensure_ascii=False).encode()
    except (URLError,OSError):
        return 502,{},json.dumps({'error':{'code':'PREVIEW_CONNECTION_FAILED','message':'Tailscale 연결과 DNS 설정, 팀 테스트 서버 실행 상태를 확인하세요.'}},ensure_ascii=False).encode()

def make_handler(upstream):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def handle_request(self):
            host=urlsplit('http://'+self.headers.get('Host',''))
            supplied=self.headers.get('Origin')
            if host.hostname not in ('127.0.0.1','localhost') or (supplied and supplied not in ('http://127.0.0.1:5173','http://localhost:5173')):
                self.send_error(403);return
            try:size=int(self.headers.get('Content-Length','0'))
            except ValueError:self.send_error(400);return
            if size<0 or size>MAX_REQUEST:self.send_error(413);return
            if self.headers.get('Transfer-Encoding') or self.headers.get('Content-Encoding','identity')!='identity':
                self.send_error(400);return
            code,headers,body=relay(upstream,self.command,self.path,self.headers,self.rfile.read(size))
            self.send_response(code)
            for k,v in headers.items():self.send_header(k,v)
            if not any(k.lower()=='content-type' for k in headers):self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Length',str(len(body)));self.end_headers()
            if self.command!='HEAD':self.wfile.write(body)
        do_GET=do_HEAD=do_POST=do_PUT=do_PATCH=do_DELETE=do_OPTIONS=handle_request
    return Handler

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--team-origin',required=True);p.add_argument('--port',type=int,default=18040)
    args=p.parse_args()
    try:
        upstream=origin(args.team_origin)
        if not 1024<=args.port<=65535:raise ValueError('Unprivileged port required')
    except ValueError:p.error('Invalid team origin or port')
    server=ThreadingHTTPServer(('127.0.0.1',args.port),make_handler(upstream))
    print('Read-only preview relay: http://127.0.0.1:'+str(args.port),flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
if __name__=='__main__':main()
