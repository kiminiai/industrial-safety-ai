"""Bound request bodies before application processing; never log source text."""
import json
import re
import uuid

class RequestBoundaryMiddleware:
    def __init__(self,app,max_bytes=2*1024*1024):
        self.app=app; self.max_bytes=max_bytes
    async def __call__(self,scope,receive,send):
        if scope['type']!='http': return await self.app(scope,receive,send)
        headers=dict(scope.get('headers',[]))
        given=headers.get(b'x-request-id',b'').decode('ascii',errors='ignore')
        request_id=given if re.fullmatch(r'[A-Za-z0-9_.:-]{8,100}',given) else uuid.uuid4().hex
        scope.setdefault('state',{})['request_id']=request_id
        async def send_with_id(message):
            if message['type']=='http.response.start':
                message['headers']=list(message.get('headers',[]))+[(b'x-request-id',request_id.encode()),(b'x-content-type-options',b'nosniff')]
            await send(message)
        async def reject(code,status):
            body=json.dumps({'error':{'code':code,'message':'요청 크기 또는 형식을 확인하세요.','request_id':request_id}}).encode()
            await send_with_id({'type':'http.response.start','status':status,'headers':[(b'content-type',b'application/json')]})
            await send({'type':'http.response.body','body':body})
        if scope['method'] not in ('POST','PUT','PATCH'):
            return await self.app(scope,receive,send_with_id)
        length=headers.get(b'content-length')
        if length:
            try: declared=int(length)
            except ValueError: return await reject('INVALID_CONTENT_LENGTH',400)
            if declared<0: return await reject('INVALID_CONTENT_LENGTH',400)
            if declared>self.max_bytes: return await reject('REQUEST_TOO_LARGE',413)
        if headers.get(b'content-encoding',b'identity') not in (b'identity',b''):
            return await reject('UNSUPPORTED_CONTENT_ENCODING',415)
        chunks=[]; size=0
        while True:
            message=await receive()
            if message['type']=='http.disconnect': return
            chunk=message.get('body',b''); size+=len(chunk)
            if size>self.max_bytes: return await reject('REQUEST_TOO_LARGE',413)
            chunks.append(chunk)
            if not message.get('more_body',False): break
        delivered=False
        async def replay():
            nonlocal delivered
            if not delivered:
                delivered=True
                return {'type':'http.request','body':b''.join(chunks),'more_body':False}
            return await receive()
        await self.app(scope,replay,send_with_id)
