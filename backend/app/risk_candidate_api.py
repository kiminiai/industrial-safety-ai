from .private_tracing import trace_stage
"""E5 hazard groups with separate representative/supporting provenance."""
import copy
from fastapi import Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from .candidate_api import digest
from .e5_search import AnalysisE5Search
from .errors import DomainError
from .search_service import retrieve
from .retrieval_evidence import build_evidence,ANALYST_COMMIT,EVIDENCE_BLOB
from .search_quality import candidate_trace,evidence_guidance
from .candidate_conditions import (POLICY_VERSION,has_asphyxiation_context,needs_asphyxiation_context,
    chemical_operation,matches_chemical_operation)
from .external_references import find_external_references
from .public_media_links import discover as discover_public_media
from .search_evidence import capture as capture_search_evidence

CONTRACT_VERSION='risk-candidates-v1'
class RiskCandidateRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    query:str=Field(min_length=1,max_length=10000)
    include_external_reference_cases:bool=False
    expected_search_fingerprint:str|None=Field(default=None,pattern=r'^[0-9a-f]{64}$')
    excluded_candidate_ids:list[str]=Field(default_factory=list,max_length=20)
    @field_validator('excluded_candidate_ids')
    @classmethod
    def valid_exclusions(cls,value):
        import re
        if len(set(value))!=len(value) or any(not re.fullmatch(r'[0-9a-f]{64}',v) for v in value):
            raise ValueError('Use distinct candidate IDs from this result.')
        return value
    @field_validator('query')
    @classmethod
    def query_text(cls,value):
        if not value.strip() or '\x00' in value:raise ValueError('Nonblank work query required')
        value.encode('utf-8');return value

@trace_stage("assessment.search")
def risk_candidates(repo,search,request):
    if not isinstance(search,AnalysisE5Search):
        raise DomainError('E5_SEARCH_NOT_CONFIGURED','분석팀 E5 위험요인 후보 검색이 연결되지 않았습니다.',503)
    identity={**search.status(),'candidate_policy':POLICY_VERSION};fingerprint=digest(identity)
    if request.expected_search_fingerprint and request.expected_search_fingerprint!=fingerprint:
        raise DomainError('SEARCH_VERSION_CONFLICT','검색 모델·자료 버전이 바뀌었습니다. 다시 검색하세요.',409)
    if request.excluded_candidate_ids and not request.expected_search_fingerprint:
        raise DomainError('SEARCH_FINGERPRINT_REQUIRED','제외한 후보의 검색 버전을 함께 보내세요.',422)
    raw=retrieve(repo,search,request.query,20)
    # The approved analyst function controls whitespace-only grouping and order.
    groups=search.aggregate(raw['items'],top_k=20)
    by_id={d['document_id']:d for d in raw['items']}
    def candidate_id(group):
        return digest([fingerprint,group['representative_document_id'],group['risk_factor']])
    excluded=set(request.excluded_candidate_ids)
    available_ids={candidate_id(group) for group in groups}
    if not excluded <= available_ids:
        raise DomainError('INVALID_CANDIDATE_EXCLUSION','현재 검색 결과에 있는 후보만 제외할 수 있습니다. 다시 검색하세요.',409)
    context_present=has_asphyxiation_context(request.query)
    withheld={group['representative_document_id'] for group in groups
              if not context_present and needs_asphyxiation_context(group,by_id)}
    operation=chemical_operation(request.query)
    work_withheld={group['representative_document_id'] for group in groups
        if operation and any(not matches_chemical_operation(by_id[s['document_id']],operation)
                             for s in group['supporting_documents'])}
    withheld |= work_withheld
    eligible=[group for group in groups if candidate_id(group) not in excluded
              and group['representative_document_id'] not in withheld]
    items=[]
    for group in eligible[:5]:
        representative=by_id[group['representative_document_id']]
        docs=[copy.deepcopy(by_id[s['document_id']]) for s in group['supporting_documents']]
        records={r['record_id']:r for doc in docs for r in doc['source_records']}
        item=copy.deepcopy(representative)
        item.update(rank=len(items)+1,first_rank=group['first_rank'],risk_factor=group['risk_factor'],
            representative_document_id=representative['document_id'],
            candidate_id=candidate_id(group),
            # Analyst supporting_documents includes the representative itself.
            supporting_documents=docs,group_source_ids=copy.deepcopy(group['source_ids']),
            group_source_records=list(records.values()),group_source_count=len(records),
            current_measures_verified=False,relevance=None,condition_alignment='unreviewed')
        item['evidence_bundle']=build_evidence(request.query,group,docs)
        evidence=item['evidence_bundle']
        reference=next(d for d in evidence['reference_documents']
                       if d['document_id']==representative['document_id'])
        item['review_flags']=['CONDITION_ALIGNMENT_UNREVIEWED']
        # Use the pinned analyst's missing-value interpretation, preserving raw metadata.
        for field in ('current_measure','additional_measure'):
            if reference[field] is None:
                item['review_flags'].append('REPRESENTATIVE_'+field.upper()+'_MISSING')
            if evidence[field+'_evidence_status']=='not_found_in_pool':
                item['review_flags'].append(field.upper()+'_NOT_FOUND_IN_POOL')
        items.append(item)
        item['evidence_guidance']=evidence_guidance(item['evidence_bundle'])
    body={'contract_version':CONTRACT_VERSION,'result_stage':'risk_candidate_recommendation',
          'query':request.query,'search_identity':identity,'search_fingerprint':fingerprint,
          'items':items,'state':'results' if items else 'no_results',
          'no_results_reason':(None if items else 'no_retrieved_documents' if not raw['items'] else
                               'work_conditions_need_clarification' if withheld and not eligible and not excluded else
                               'all_candidates_excluded' if groups and not eligible else 'no_candidate_groups'),
          'counts':{'raw_retrieved_documents':len(raw['items']),'unique_risks_in_pool':len(groups),
                    'returned_candidates':len(items),'raw_pool_k':20,'candidate_top_k':5},
          'review_status':'needs_human_review',
          'evidence_processing':{'contract':'retrieval-evidence-v1','analysis_commit':ANALYST_COMMIT,'module_blob':EVIDENCE_BLOB},
          'review_flags':(['FEWER_THAN_FIVE_CANDIDATES'] if len(items)<5 else []) +
                         (['RAW_POOL_DOMINATED_BY_DUPLICATE_RISKS'] if len(raw['items'])>=5 and len(groups)<5 else []),
          'selection':{'excluded_candidate_ids':request.excluded_candidate_ids,
                       'remaining_unique_risks_in_pool':len(eligible),'scope':'same_top20_pool',
                       'automatic_relevance_filter_applied':bool(withheld)},
          'condition_guard':{'policy':POLICY_VERSION,'asphyxiation_context_provided':context_present,
                             'chemical_operation_requested':bool(operation),
                             'work_mismatch_withheld_count':len(work_withheld),
                             'withheld_group_count':len(withheld),'reason':('chemical_work_context_mismatch' if work_withheld else 'asphyxiation_context_not_provided' if withheld else None),
                             'historical_sources_changed':False,'automatic_safety_verdict':False},
          'quality_validated':False,'semantic_dedup_applied':False,'whitespace_dedup_applied':True,
          'notice':'E5 검색 상위 20개 문서에서 공백 차이만 통합한 위험요인 후보 최대 5개입니다. 대표·보조 문서의 조치는 별도이며 검색 점수는 위험등급이나 안전성 판정이 아닙니다.'}
    body['diagnostics']=candidate_trace(raw['items'],groups,eligible,eligible[:5])
    for row in body['diagnostics']['documents']:
        if row['representative_document_id'] in withheld:
            row['disposition']='work_context_mismatch' if row['representative_document_id'] in work_withheld else 'work_condition_context_missing'
    body['external_references']=find_external_references(request.query)
    body['external_references']['public_media_links']=discover_public_media(request.query)
    if request.include_external_reference_cases:
        from .reviewed_reference_cases import from_environment
        index=None
        try:
            index=from_environment()
            review=index.summary if index else {'status':'not_configured','approved_pairs':0}
        except (OSError,ValueError,KeyError,TypeError,UnicodeError):
            review={'status':'unavailable','code':'REFERENCE_REVIEW_INVALID','approved_pairs':0}
        for item in body['items']:
            item['external_reference_cases']=index.for_sources(item['group_source_ids'],repo) if index else []
        body['external_reference_case_review']={**review,'auto_apply':False,
            'auto_append_to_llm_context':False,'historical_reference_only':True}
    body['snapshot_id']=digest(body)
    return body

def install_risk_candidate_routes(api,repo,get_search):
    @api.post('/search/risk-candidates')
    def grouped_candidates(data:RiskCandidateRequest,response:Response,request:Request):
        response.headers['Cache-Control']='no-store'
        result = risk_candidates(repo,get_search(),data)
        status = capture_search_evidence(result, getattr(request.state, 'request_id', None))
        if status != 'disabled':
            response.headers['X-Search-Evidence-Status'] = status
        return result
