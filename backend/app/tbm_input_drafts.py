"""Private unfinished TBM input; no model, invented defaults or meeting claims."""
import json
from fastapi import Depends,Query,Response
from pydantic import BaseModel,ConfigDict,Field,field_validator
from sqlalchemy import select,insert,update,func
from .access_store import input_drafts,users
from .errors import DomainError
from .tbm_models import AssessmentReference,checked_text


class PartialInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    site_id:str|None=Field(default=None,max_length=120)
    title:str|None=Field(default=None,max_length=300)
    work_date:str|None=Field(default=None,max_length=10)
    work_text:str|None=Field(default=None,max_length=7000)
    prepared_by:str|None=Field(default=None,max_length=100)
    weather:str|None=Field(default=None,max_length=1000)
    company_rules:str|None=Field(default=None,max_length=5000)
    work_plan:str|None=Field(default=None,max_length=5000)
    changes:str|None=Field(default=None,max_length=3000)
    additional_notes:str|None=Field(default=None,max_length=3000)
    assessment_reference:AssessmentReference|None=None
    reference_chunk_ids:list[str]=Field(default_factory=list,max_length=20)

    @field_validator('site_id','title','work_date','work_text','prepared_by','weather',
                     'company_rules','work_plan','changes','additional_notes')
    @classmethod
    def preserve(cls,value):return checked_text(value) if value is not None else None

    @field_validator('reference_chunk_ids')
    @classmethod
    def references(cls,value):
        if len(set(value))!=len(value) or any(not 1<=len(v)<=120 for v in value):raise ValueError('Invalid reference IDs')
        for v in value:checked_text(v)
        return value


class SaveInputDraft(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_version:int=Field(strict=True,ge=0,le=2147483646)
    input:PartialInput


def view(row):
    return {'draft_id':row['draft_id'],'version':row['version'],'input':json.loads(row['input_json']),
            'created_at':row['created_at'],'updated_at':row['updated_at'],
            'state':'unfinished_input','preparation_created':False,'references_verified':False}


def install_input_drafts(api,available,actor):
    def query(user,draft_id):
        return (input_drafts.c.user_id==user['user_id']) & (input_drafts.c.draft_id==draft_id)

    @api.put('/tbm/input-drafts/{draft_id}')
    def save(draft_id:str,data:SaveInputDraft,response:Response,user=Depends(actor)):
        import re
        if not re.fullmatch(r'[A-Za-z0-9_-]{8,64}',draft_id):raise DomainError('INVALID_DRAFT_ID','임시저장 식별자를 확인하세요.',422)
        current=available();encoded=json.dumps(data.input.model_dump(mode='json'),ensure_ascii=False,sort_keys=True)
        if len(encoded.encode('utf-8'))>60000:raise DomainError('DRAFT_TOO_LARGE','임시저장 용량을 초과했습니다.',422)
        with current.transaction() as c:
            c.execute(select(users.c.user_id).where(users.c.user_id==user['user_id']).with_for_update()).one()
            row=c.execute(select(input_drafts).where(query(user,draft_id))).mappings().first()
            duplicate=bool(row and row['version']==data.expected_version+1 and row['input_json']==encoded)
            if not duplicate and (row['version'] if row else 0)!=data.expected_version:
                raise DomainError('VERSION_CONFLICT','다른 저장이 먼저 반영됐습니다. 최신 입력을 확인하세요.',409)
            stamp=int(current.clock())
            values={'version':data.expected_version+1,'input_json':encoded,'updated_at':stamp}
            if duplicate:pass
            elif row:c.execute(update(input_drafts).where(query(user,draft_id)).values(**values))
            else:c.execute(insert(input_drafts).values(**values,user_id=user['user_id'],draft_id=draft_id,created_at=stamp))
            result=c.execute(select(input_drafts).where(query(user,draft_id))).mappings().one()
        response.headers['Cache-Control']='no-store';return {**view(result),'duplicate':duplicate}

    @api.get('/tbm/input-drafts')
    def listing(response:Response,user=Depends(actor),limit:int=Query(20,ge=1,le=100),offset:int=Query(0,ge=0,le=100000)):
        with available().engine.connect() as c:
            base=select(input_drafts).where(input_drafts.c.user_id==user['user_id'])
            total=c.execute(select(func.count()).select_from(base.subquery())).scalar()
            rows=c.execute(base.order_by(input_drafts.c.updated_at.desc(),input_drafts.c.draft_id).limit(limit).offset(offset)).mappings()
            items=[{'draft_id':r['draft_id'],'version':r['version'],'title':json.loads(r['input_json']).get('title'),
                    'updated_at':r['updated_at'],'state':'unfinished_input'} for r in rows]
        response.headers['Cache-Control']='no-store';return {'total':total,'items':items}

    @api.get('/tbm/input-drafts/{draft_id}')
    def get(draft_id:str,response:Response,user=Depends(actor)):
        with available().engine.connect() as c:
            row=c.execute(select(input_drafts).where(query(user,draft_id))).mappings().first()
        if not row:raise DomainError('NOT_FOUND','본인의 임시저장 입력을 찾지 못했습니다.',404)
        response.headers['Cache-Control']='no-store';return view(row)
