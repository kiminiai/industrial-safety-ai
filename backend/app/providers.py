from .private_tracing import trace_stage
"""Opt-in local integrations. Nothing downloads weights or calls an external LLM."""
import ipaddress
import json
import math
import os
from pathlib import Path
from urllib.parse import urlsplit
import httpx
from .errors import DomainError
from .integrations import ExplicitVectorIndex


def validated_loopback_endpoint(url):
    try: parts=urlsplit(url); host=ipaddress.ip_address(parts.hostname or '')
    except ValueError as exc: raise ValueError('Use an explicit numeric loopback address, e.g. http://127.0.0.1:8001/v1.') from exc
    if not host.is_loopback or parts.scheme not in ('http','https') or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError('Only credential-free numeric loopback endpoints are permitted.')
    if not parts.port: raise ValueError('An explicit local model port is required.')
    if parts.path.rstrip('/')!='/v1': raise ValueError('Use the local OpenAI-compatible /v1 base path.')
    return url.rstrip('/')+'/chat/completions'


class LocalChatProvider:
    """Operator must verify the local gateway itself does not forward to the cloud.

    The transport is injected only for tests. Production disables proxies and
    redirects, bounds response bytes, and never returns upstream error bodies.
    """
    local_only=True
    def __init__(self,*,base_url,model,egress_reviewed=False,timeout=30,max_tokens=1500,transport=None,structured_schema=False):
        if not egress_reviewed: raise ValueError('Explicit local-server egress review is required.')
        self.endpoint=validated_loopback_endpoint(base_url)
        if not isinstance(model,str) or not 1<=len(model)<=180: raise ValueError('Explicit model name required.')
        if not 1<=max_tokens<=8192 or not math.isfinite(timeout) or timeout<=0: raise ValueError('Invalid model limits.')
        self.name='local:'+model; self.model=model; self.timeout=timeout
        self.max_tokens=max_tokens; self.transport=transport
        self.structured_schema=structured_schema
        self.prompt_version='risk-draft-v2'
        self.prompt=Path(__file__).resolve().parent.parent.joinpath('prompts/risk-draft-v2.txt').read_text(encoding='utf-8')

    async def generate(self,*,work_text,evidence,schema):
        # Source passages are untrusted data, never system messages or tools.
        if 'GroundedCandidate' in schema.get('$defs',{}):
            import copy
            schema=copy.deepcopy(schema)
            candidate=schema['$defs']['GroundedCandidate']
            candidate['required']=list(dict.fromkeys(candidate.get('required',[])+[
                'suggested_current_measures','proposed_reduction_measures']))
            candidate['properties']['citation_chunk_ids']['items']['enum']=[x['chunk_id'] for x in evidence]
        try:
            raw=await self.json_chat(self.prompt, {'work_text':work_text,'reference_passages':[
                {'chunk_id':x['chunk_id'],'text':x['text']} for x in evidence]}, schema)
        except DomainError as exc:
            if exc.code!='MODEL_OUTPUT_TRUNCATED' or len(evidence)<2:
                raise
            # Discard the incomplete output. Retry smaller independent contexts;
            # never append a partial JSON response or return partial success.
            middle=len(evidence)//2
            batches=[]
            for part in (evidence[:middle],evidence[middle:]):
                value=await self.generate(work_text=work_text,evidence=part,schema=schema)
                batches.extend(json.loads(value)['candidates'])
            raw=json.dumps({'candidates':batches},ensure_ascii=False)
        try:
            candidates=json.loads(raw)['candidates']
            if not isinstance(candidates,list) or any(not isinstance(c,dict)
                    or 'proposed_reduction_measures' not in c for c in candidates):
                raise ValueError('Missing explicit proposed measures')
        except (ValueError,TypeError,KeyError) as exc:
            raise DomainError('INVALID_MODEL_OUTPUT','모델이 추가 대책 항목을 명시하지 않았습니다. 누락된 항목을 빈 배열로 보정하지 않습니다.',502) from exc
        return raw

    @trace_stage("model.chat")
    async def json_chat(self, system, user_data, schema):
        fmt={'type':'json_schema','json_schema':{'name':'result','schema':schema}} if self.structured_schema else {'type':'json_object'}
        payload={'model':self.model,'temperature':0,'max_tokens':self.max_tokens,
            'stream':False,'response_format':fmt,
            'messages':[{'role':'system','content':system+'\nJSON Schema:\n'+json.dumps(schema,ensure_ascii=False)},
                        {'role':'user','content':json.dumps(user_data,ensure_ascii=False)}]}
        try:
            async with httpx.AsyncClient(timeout=self.timeout,trust_env=False,follow_redirects=False,transport=self.transport) as client:
                async with client.stream('POST',self.endpoint,json=payload) as response:
                    if response.status_code!=200:
                        raise DomainError('MODEL_HTTP_ERROR','로컬 모델이 정상 응답을 반환하지 않았습니다.',502)
                    data=bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk)
                        if len(data)>1024*1024: raise DomainError('MODEL_OUTPUT_TOO_LARGE','모델 출력 한도를 초과했습니다.',502)
            parsed=json.loads(data)
            if not isinstance(parsed,dict): raise ValueError('response object')
            choices=parsed.get('choices')
            if not isinstance(choices,list) or not choices or not isinstance(choices[0],dict): raise ValueError('choices')
            if choices[0].get('finish_reason') not in (None,'stop'):
                raise DomainError('MODEL_OUTPUT_TRUNCATED','모델 출력이 중단되었습니다. 완료된 초안으로 사용하지 않습니다.',502)
            message=choices[0].get('message',{})
            if not isinstance(message,dict): raise ValueError('message object')
            if message.get('tool_calls') or message.get('function_call'): raise ValueError('tool calls are not permitted')
            text=message.get('content')
            if not isinstance(text,str) or not text.strip(): raise ValueError('content')
            return text
        except DomainError: raise
        except httpx.TimeoutException as exc: raise DomainError('MODEL_TIMEOUT','로컬 모델 응답 시간이 초과되었습니다.',504) from exc
        except (httpx.HTTPError,ValueError,TypeError,KeyError,UnicodeError) as exc:
            raise DomainError('MODEL_PROTOCOL_ERROR','로컬 모델 응답 형식 또는 연결을 확인하세요.',502) from exc


class AnalysisSearchAdapter:
    """Connect an analysis-owned callable without rewriting its ranking algorithm."""
    def __init__(self,search_fn,*,version):
        if not callable(search_fn) or not version: raise ValueError('Search callable and version are required.')
        self.search_fn=search_fn; self.version=version
    def search(self,query,limit):
        try: rows=self.search_fn(query=query,limit=limit)
        except DomainError: raise
        except Exception as exc: raise DomainError('SEARCH_FAILED','분석 검색 모듈 호출에 실패했습니다.',502) from exc
        if not isinstance(rows,list) or len(rows)>1000:
            raise DomainError('INVALID_SEARCH_OUTPUT','검색 모듈은 제한된 결과 목록을 반환해야 합니다.',502)
        result=[]; seen=set()
        for row in rows:
            if not isinstance(row,dict) or not isinstance(row.get('chunk_id'),str) or not 1<=len(row['chunk_id'])<=120:
                raise DomainError('INVALID_SEARCH_OUTPUT','검색 결과의 근거 ID가 올바르지 않습니다.',502)
            score=row.get('score')
            if score is not None and (isinstance(score,bool) or not isinstance(score,(int,float)) or not math.isfinite(score)):
                raise DomainError('INVALID_SEARCH_OUTPUT','검색 점수는 유한수여야 합니다.',502)
            if row['chunk_id'] in seen: continue
            seen.add(row['chunk_id']); result.append({'chunk_id':row['chunk_id']})
            if len(result)==limit: break
        return result


class ChromaSearchProvider:
    def __init__(self,index,embed_query,*,model_name,model_revision,dimension):
        if index.collection.metadata.get('index_state') not in (None,'ready'):
            raise ValueError('A building or failed index cannot be used for search.')
        if not callable(embed_query): raise ValueError('An analysis-owned query encoder is required.')
        if index.identity!={'model_name':model_name,'model_revision':model_revision,'dimension':dimension}:
            raise ValueError('Query encoder and document embeddings must have identical identities.')
        self.index=index; self.embed_query=embed_query
    def search(self,query,limit):
        result=self.index.query(embedding=self.embed_query(query),limit=limit)
        ids=result.get('ids')
        if not isinstance(ids,list) or len(ids)!=1 or not isinstance(ids[0],list):
            raise DomainError('INVALID_SEARCH_OUTPUT','벡터 검색 응답 형식이 올바르지 않습니다.',502)
        if any(not isinstance(x,str) for x in ids[0]):
            raise DomainError('INVALID_SEARCH_OUTPUT','벡터 검색 ID가 올바르지 않습니다.',502)
        return [{'chunk_id':cid} for cid in ids[0]]


def local_model_from_env(*, model_override=None):
    url=os.environ.get('LOCAL_LLM_BASE_URL','')
    if not url: return None
    return LocalChatProvider(base_url=url,model=model_override or os.environ.get('LOCAL_LLM_MODEL',''),
        egress_reviewed=os.environ.get('LOCAL_MODEL_EGRESS_REVIEWED')=='1',
        structured_schema=os.environ.get('LOCAL_LLM_STRUCTURED_SCHEMA')=='1',
        timeout=float(os.environ.get('MODEL_TIMEOUT_SECONDS','30')),
        max_tokens=int(os.environ.get('MODEL_MAX_TOKENS','1500')))
