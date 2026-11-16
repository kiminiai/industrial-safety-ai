"""Deterministic source-field inspection; no generated measures or safety verdicts."""
from .draft_review import review_packet
from .errors import DomainError


def source_measures(repo,run):
    packet=review_packet(run)
    evidence=run['evidence']
    ids=[e['chunk_id'] for e in evidence]
    if not 1<=len(ids)<=10 or len(set(ids))!=len(ids):
        raise DomainError('INVALID_DRAFT_RECORD','초안 근거 연결을 확인해 주세요.',502)
    current={e['chunk_id']:e for e in repo.chunks(ids)}
    fields=repo.source_measure_items(ids)
    items=[]
    for saved in evidence:
        cid=saved['chunk_id']
        if current[cid]!=saved:
            raise DomainError('SOURCE_CHANGED_DURING_REVIEW','조회 중 원본 근거가 변경됐습니다. 다시 확인해 주세요.',409)
        row=fields.get(cid)
        flags=[]
        if row is None:flags.append('STRUCTURED_FIELDS_UNAVAILABLE')
        source_current=row['current_measures'] if row else None
        source_additional=row['additional_measures'] if row else None
        if not source_additional:flags.append('SOURCE_ADDITIONAL_MEASURE_MISSING')
        if source_current and source_additional and source_current.strip()==source_additional.strip():
            flags.append('EXACT_SOURCE_CURRENT_ADDITIONAL_REPEAT')
        cited=[i for i in packet['items'] if cid in i['citation_chunk_ids']]
        if source_additional and any(not i['proposed_reduction_measures'] for i in cited):
            flags.append('SOURCE_AVAILABLE_MODEL_PROPOSAL_EMPTY')
        items.append({'evidence':saved,'catalog_id':row['catalog_id'] if row else None,
            'work_step':row['work_step'] if row else None,'source_hazard':row['hazard'] if row else None,
            'source_current_measures':source_current,'source_additional_measures':source_additional,
            'cited_candidate_indexes':[i['candidate_index'] for i in cited],'review_flags':flags})
    return {'contract_version':'source-measures-v1','run_id':run['run_id'],'items':items,
        'source_basis':'current_ingested_reference','generation_time_snapshot_available':False,
        'model_called':False,'assessment_modified':False,'safety_assessed':False,'semantic_grounding_verified':False,
        'notice':'원본 필드의 그대로인 참고값입니다. 모델 제안·현재 현장 조치·채택 대책과 구분하며 사람이 적합성을 검토해야 합니다.'}
