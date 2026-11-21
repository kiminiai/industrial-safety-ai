from .private_tracing import trace_stage
"""Grounded draft orchestration, durable request deduplication and fail-closed egress."""
import asyncio
import hashlib
import json
import time
import math
from functools import partial
import anyio
from pydantic import ValidationError
from sqlalchemy import select, insert, update
from .db import now, acquire_operation_lock
from .errors import DomainError
from .integrations import DisabledDraft
from .models import GeneratedDraft
from .public_corpus import ensure_source_purpose
from .repository import dump, new_id
from . import tables as t
from .draft_selection import preserve_selection,SOURCE_LABEL
from .candidate_conditions import chemical_operation,matches_chemical_operation

class DraftService:
    def __init__(self, repository, provider=None, timeout_seconds=30):
        if not math.isfinite(timeout_seconds) or timeout_seconds<=0: raise ValueError('Model timeout must be positive.')
        self.repository=repository; self.provider=provider or DisabledDraft()
        self.timeout_seconds=timeout_seconds
        self.semaphore=asyncio.Semaphore(1)

    async def _io(self, fn, *args):
        return await anyio.to_thread.run_sync(partial(fn,*args))

    @staticmethod
    def _response(run_id, data, evidence):
        reference_indexes=[i for i,c in enumerate(data['candidates']) if c['hazard'].startswith(SOURCE_LABEL)]
        return {'run_id':run_id,'status':'draft','data':data,'evidence':evidence,
                'selection_coverage':{'source_reference_candidate_indexes':reference_indexes,
                    'source_reference_count':len(reference_indexes),'automatic_safety_verdict':False},
                'notice':'AI 참고 초안입니다. 현장 적합성과 조치 이행 여부는 사람이 확인해야 합니다.'}

    def _lookup_request(self, key, digest):
        if key is None: return None
        with self.repository.db.session() as c:
            existing=c.execute(select(t.draft_requests).where(t.draft_requests.c.request_key == key)).fetchone()
        return self._replay(existing,digest) if existing else None

    def _replay(self, existing, digest):
        if existing['request_hash']!=digest:
            raise DomainError('IDEMPOTENCY_CONFLICT','동일 생성 요청 키가 다른 내용으로 재사용되었습니다.',409)
        run=self.repository.draft_run(existing['run_id'])
        if run['status']=='succeeded':
            return self._response(run['run_id'],run['data'],run['evidence'])
        if run['status']=='running':
            raise DomainError('DRAFT_IN_PROGRESS','동일 초안 요청이 처리 중입니다. 새 요청을 만들지 말고 상태를 확인하세요.',409)
        raise DomainError('PREVIOUS_DRAFT_FAILED','동일 요청의 이전 실행이 실패했습니다. 입력을 확인한 뒤 새 요청 키를 사용하세요.',409)

    def _begin(self, request, evidence, key, digest):
        with self.repository.db.session(write=True) as c:
            if key:
                acquire_operation_lock(c,'draft:'+hashlib.sha256(key.encode()).hexdigest())
                existing=c.execute(select(t.draft_requests).where(t.draft_requests.c.request_key == key).with_for_update()).fetchone()
                if existing: return None,dict(existing)
            run_id=new_id('run')
            c.execute(insert(t.ai_runs).values(run_id=run_id,work_text=request.work_text,
                model_name=self.provider.name,prompt_version=getattr(self.provider,'prompt_version','risk-draft-v1'),status='running',created_at=now()))
            c.executemany(insert(t.retrieval_evidence),[
                {'run_id':run_id,'chunk_id':e['chunk_id'],'rank':i+1,'used_in_output':0}
                for i,e in enumerate(evidence)])
            if key: c.execute(insert(t.draft_requests).values(request_key=key,request_hash=digest,run_id=run_id))
            return run_id,None

    def _succeed(self,run_id,result,cited,start):
        with self.repository.db.session(write=True) as c:
            changed=c.execute(update(t.ai_runs).where(t.ai_runs.c.run_id==run_id,t.ai_runs.c.status=='running')
                .values(status='succeeded',output_json=result.model_dump_json(),elapsed_ms=(time.perf_counter()-start)*1000))
            if changed.rowcount != 1:
                raise DomainError('RUN_STATE_CONFLICT','초안 상태가 변경되어 결과를 저장하지 않았습니다.',409)
            c.execute(update(t.retrieval_evidence).where(t.retrieval_evidence.c.run_id==run_id,
                t.retrieval_evidence.c.chunk_id.in_(cited)).values(used_in_output=1))

    def _fail(self,run_id,code,start):
        with self.repository.db.session(write=True) as c:
            c.execute(update(t.ai_runs).where(t.ai_runs.c.run_id==run_id,t.ai_runs.c.status=='running')
                .values(status='failed',error_code=code,elapsed_ms=(time.perf_counter()-start)*1000))

    @trace_stage("assessment.generate")
    async def generate(self,request,request_key=None):
        digest=hashlib.sha256(dump(request.model_dump(mode='json')).encode()).hexdigest()
        previous=await self._io(self._lookup_request,request_key,digest)
        if previous: return previous
        if isinstance(self.provider,DisabledDraft):
            raise DomainError('MODEL_NOT_CONFIGURED','승인된 LLM 실행 경로가 연결되지 않았습니다.',503)
        chunk_ids=list(dict.fromkeys(request.chunk_ids))
        if not chunk_ids: raise DomainError('INSUFFICIENT_EVIDENCE','참고자료를 먼저 선택해야 합니다.',422)
        evidence=await self._io(self.repository.chunks,chunk_ids)
        ensure_source_purpose(evidence, 'risk_assessment')
        operation=chemical_operation(request.work_text)
        if operation:
            sources=await self._io(self.repository.source_measure_items,chunk_ids)
            if any(cid not in sources or not matches_chemical_operation(
                    {'metadata':sources[cid]},operation) for cid in chunk_ids):
                raise DomainError('WORK_CONTEXT_MISMATCH','선택한 참고자료의 작업이 입력한 화학물질 취급 작업과 다릅니다. 다시 검색해 주세요.',422)
        if not getattr(self.provider,'local_only',False) and any(e['usage_scope']!='external_approved' for e in evidence):
            raise DomainError('DATA_EGRESS_NOT_APPROVED','기업자료의 외부 모델 전송은 승인 전 차단됩니다.',403)
        if not getattr(self.provider,'local_only',False):
            raise DomainError('EXTERNAL_PROVIDER_DISABLED','외부 모델과 작업정보 전송 정책의 별도 승인이 필요합니다.',403)
        if sum(len(e['text']) for e in evidence)>40000:
            raise DomainError('CONTEXT_TOO_LARGE','선택한 근거가 길어서 입력 한도를 초과했습니다.',422)
        if self.semaphore.locked(): raise DomainError('MODEL_BUSY','다른 생성 요청이 처리 중입니다.',429)
        async with self.semaphore:
            # A DB thread can commit after its awaiting task was cancelled. Wait
            # for its result before recording cancellation, so no orphaned run
            # remains 'running' and blocks the same idempotency key forever.
            begin_task=asyncio.create_task(self._io(self._begin,request,evidence,request_key,digest))
            try:
                run_id,existing=await asyncio.shield(begin_task)
            except asyncio.CancelledError:
                with anyio.CancelScope(shield=True):
                    run_id,existing=await asyncio.shield(begin_task)
                    if run_id is not None:
                        await self._io(self._fail,run_id,'CANCELLED',time.perf_counter())
                raise
            if existing: return await self._io(self._replay,existing,digest)
            start=time.perf_counter()
            try:
                raw=await asyncio.wait_for(self.provider.generate(work_text=request.work_text,evidence=evidence,
                    schema=GeneratedDraft.model_json_schema()),timeout=self.timeout_seconds)
                if isinstance(raw,str):
                    if len(raw)>100000: raise DomainError('MODEL_OUTPUT_TOO_LARGE','모델 출력 한도를 초과했습니다.',502)
                    result=GeneratedDraft.model_validate_json(raw)
                else:
                    if len(json.dumps(raw,ensure_ascii=False))>100000:
                        raise DomainError('MODEL_OUTPUT_TOO_LARGE','모델 출력 한도를 초과했습니다.',502)
                    result=GeneratedDraft.model_validate(raw)
                if not result.candidates:
                    raise DomainError('INSUFFICIENT_EVIDENCE','제공된 근거로 초안을 만들기 어렵습니다. 작업조건이나 참고자료를 보완하세요.',422)
                cited={cid for item in result.candidates for cid in item.citation_chunk_ids}
                if not cited <= {e['chunk_id'] for e in evidence}:
                    raise DomainError('INVALID_CITATION','실제 전달하지 않은 근거를 AI가 인용했습니다.',502)
                result=await self._io(preserve_selection,self.repository,result,evidence)
                cited={cid for item in result.candidates for cid in item.citation_chunk_ids}
                await self._io(self._succeed,run_id,result,cited,start)
                return self._response(run_id,result.model_dump(),evidence)
            except asyncio.CancelledError:
                # Attempt to persist cancellation, without swallowing cancellation itself.
                with anyio.CancelScope(shield=True):
                    await self._io(self._fail,run_id,'CANCELLED',start)
                raise
            except Exception as exc:
                if isinstance(exc,DomainError): err=exc
                elif isinstance(exc,TimeoutError): err=DomainError('MODEL_TIMEOUT','모델 응답 시간이 초과되었습니다.',504)
                elif isinstance(exc,ValidationError): err=DomainError('INVALID_MODEL_OUTPUT','모델 응답 구조가 올바르지 않습니다.',502)
                else: err=DomainError('MODEL_FAILED','모델 호출 또는 결과 저장에 실패했습니다.',502)
                await self._io(self._fail,run_id,err.code,start)
                raise err from exc
