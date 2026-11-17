"""Versioned administrator report drafts from explicit approved revisions."""
import csv,io,json,os
from typing import Annotated
from fastapi import Depends,Header,Query,Response
from pydantic import Field
from sqlalchemy import select
from .models import StrictModel
from .errors import DomainError
from .access_store import work_items,work_events
from .workflow_api import ID,command,canonical

KIND='assessment_report'
FORMAT='provisional-approved-assessment-csv-v2'
LEGACY_FORMAT='provisional-approved-assessment-csv-v1'

class NewReport(StrictModel):
    title:Annotated[str,Field(min_length=1,max_length=300)]
    approved_request_ids:Annotated[list[ID],Field(min_length=1,max_length=50)]
    commentary:Annotated[str,Field(max_length=10000)]=''

class AmendReport(StrictModel):
    expected_version:Annotated[int,Field(strict=True,ge=1)]
    title:Annotated[str,Field(min_length=1,max_length=300)]
    commentary:Annotated[str,Field(max_length=10000)]=''
    correction_reason:Annotated[str,Field(min_length=1,max_length=3000)]

def safe_cell(value):
    text='' if value is None else str(value)
    return "'"+text if text.lstrip().startswith(('=','+','-','@')) or text.startswith(('\t','\r','\n')) else text

def csv_content(doc):
    stream=io.StringIO(newline='');w=csv.writer(stream)
    fmt=doc['format']
    if fmt not in (FORMAT,LEGACY_FORMAT):raise DomainError('REPORT_FORMAT_UNSUPPORTED','보고서 출력 서식을 확인하세요.',503)
    headings=['보고서ID','보고서버전']
    if fmt==FORMAT:headings+=['보고서제목','보고서설명']
    headings+=['요청ID','승인요청버전','평가표ID','평가표버전','현장ID','평가표제목',
                '작업','위험항목ID','위험요인','현재안전조치','기록된위험등급','추가대책','서식']
    w.writerow(headings)
    for selected in doc['selections']:
        a=selected['assessment']
        for task in a['tasks']:
            for risk in task['risk_items']:
                values=[doc['work_id'],doc['version']]
                if fmt==FORMAT:values+=[doc['title'],doc['commentary']]
                values+=[selected['request_id'],selected['approved_request_version'],
                    a['assessment_id'],a['version'],a['site_id'],a['title'],task['name'],risk['risk_item_id'],
                    risk['hazard'],risk.get('current_measures'),risk.get('current_risk_level'),
                    '\n'.join(m['text'] for m in risk.get('measures',[])),fmt]
                w.writerow([safe_cell(v) for v in values])
    return '\ufeff'+stream.getvalue()

def install_routes(api,available,admin,repo):
    def get(work_id,version=None):
        table=work_events if version is not None else work_items
        column=table.c.response_json if version is not None else table.c.payload_json
        conditions=[table.c.kind==KIND,table.c.work_id==work_id]
        if version is not None:conditions.append(table.c.version==version)
        with available().engine.connect() as c:row=c.execute(select(column).where(*conditions)).first()
        if not row:raise DomainError('NOT_FOUND','취합 보고서 버전이 없습니다.',404)
        return json.loads(row[0])

    @api.post('/assessment-reports',status_code=201)
    def create(data:NewReport,response:Response,user=Depends(admin),key:str|None=Header(None,alias='Idempotency-Key')):
        if len(set(data.approved_request_ids))!=len(data.approved_request_ids):
            raise DomainError('DUPLICATE_SELECTION','취합 대상 요청이 중복됐습니다.',422)
        def change(c,old,stamp):
            selections=[];identities=set();risk_count=0
            # Stable lock order when two administrators select the same requests.
            rows=c.execute(select(work_items.c.work_id,work_items.c.payload_json).where(
                work_items.c.kind=='assessment_request',work_items.c.work_id.in_(data.approved_request_ids))
                .order_by(work_items.c.work_id).with_for_update()).all()
            sources={r[0]:json.loads(r[1]) for r in rows}
            if set(sources)!=set(data.approved_request_ids):raise DomainError('NOT_FOUND','없는 취합 대상이 있습니다.',404)
            for rid in data.approved_request_ids:
                source=sources[rid]
                if source['state']!='approved':raise DomainError('APPROVAL_REQUIRED','검토 승인 완료된 평가표만 취합해 주세요.',409)
                identity=(source['assessment_id'],source['assessment_version'])
                if identity in identities:raise DomainError('DUPLICATE_SELECTION','평가표 버전이 중복됐습니다.',422)
                identities.add(identity);assessment=repo.revision(*identity)
                risk_count+=sum(len(t['risk_items']) for t in assessment['tasks'])
                selections.append({'request_id':rid,'approved_request_version':source['version'],
                    'approved_at':source['approved_at'],'assessment':assessment})
            result={'title':data.title,'commentary':data.commentary,'selections':selections,'state':'draft',
                'assignee_user_id':user['user_id'],'created_by':user['user_id'],'created_at':stamp,
                'last_actor':user['user_id'],'format':FORMAT,'official_template_confirmed':False,
                'selection_count':len(selections),'risk_item_count':risk_count,
                'approval_basis':'human_approval_snapshot_at_report_creation_not_current_safety_certification'}
            if risk_count>3000 or len(canonical(result).encode())>8*1024*1024:
                raise DomainError('REPORT_TOO_LARGE','취합 범위를 나눠 주세요.',422)
            return result
        response.headers['Cache-Control']='no-store'
        return command(available(),user,key,KIND,None,data.model_dump(),change)

    @api.get('/assessment-reports')
    def listing(response:Response,user=Depends(admin),limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0,le=100000)):
        with available().engine.connect() as c:
            rows=c.execute(select(work_items.c.payload_json).where(work_items.c.kind==KIND)
                .order_by(work_items.c.updated_at.desc(),work_items.c.work_id).limit(limit+1).offset(offset)).all()
        docs=[json.loads(r[0]) for r in rows[:limit]]
        response.headers['Cache-Control']='no-store'
        return {'items':[{k:d[k] for k in ('work_id','version','title','state','selection_count','risk_item_count','updated_at','format')} for d in docs],
                'has_more':len(rows)>limit}

    @api.get('/assessment-reports/{work_id}')
    def detail(work_id:str,response:Response,user=Depends(admin)):
        response.headers['Cache-Control']='no-store';return get(work_id)

    @api.get('/assessment-reports/{work_id}/revisions/{version}')
    def revision(work_id:str,version:int,response:Response,user=Depends(admin)):
        response.headers['Cache-Control']='no-store';return get(work_id,version)

    @api.post('/assessment-reports/{work_id}/amendments')
    def amend(work_id:str,data:AmendReport,response:Response,user=Depends(admin),key:str|None=Header(None,alias='Idempotency-Key')):
        def change(c,old,stamp):
            if old['version']!=data.expected_version:raise DomainError('VERSION_CONFLICT','최신 보고서 버전을 확인하세요.',409)
            result={**old,**data.model_dump(exclude={'expected_version'}),'last_actor':user['user_id']}
            if len(canonical(result).encode())>8*1024*1024:raise DomainError('REPORT_TOO_LARGE','보고서 크기 한도를 확인하세요.',422)
            return result
        response.headers['Cache-Control']='no-store'
        return command(available(),user,key,KIND,work_id,{**data.model_dump(),'operation':'amend_report'},change)

    @api.get('/assessment-reports/{work_id}/export.csv')
    def export(work_id:str,expected_version:int=Query(ge=1),user=Depends(admin)):
        if os.environ.get('ASSESSMENT_CSV_EXPORT_ENABLED','0')!='1':
            raise DomainError('CSV_EXPORT_DISABLED','CSV 출력이 비활성 상태입니다.',503)
        doc=get(work_id,expected_version)
        return Response(csv_content(doc),media_type='text/csv; charset=utf-8',headers={'Cache-Control':'no-store',
            'Content-Disposition':f'attachment; filename="assessment-report-v{expected_version}.csv"',
            'X-Report-Format':doc['format'],'X-Official-Template-Confirmed':'false','X-Content-Type-Options':'nosniff'})
