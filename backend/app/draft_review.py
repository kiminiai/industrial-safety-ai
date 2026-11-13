"""Read-only review of stored generated proposals and their actual selected evidence."""
import csv
import io
import json
from .assessment_csv import safe_cell
from .errors import DomainError
from .models import GeneratedDraft


def review_packet(run):
    if run['status'] != 'succeeded':
        raise DomainError('DRAFT_NOT_READY', '성공한 초안 실행 결과만 검토할 수 있습니다.', 409)
    data=GeneratedDraft.model_validate(run['data'])
    evidence={e['chunk_id']:e for e in run['evidence']}
    items=[]
    for index,candidate in enumerate(data.candidates):
        if any(cid not in evidence for cid in candidate.citation_chunk_ids):
            raise DomainError('INVALID_DRAFT_RECORD','저장된 초안의 근거 연결을 확인하세요.',502)
        items.append({'candidate_index':index,'hazard':candidate.hazard,
            'suggested_current_measures':candidate.suggested_current_measures,
            'proposed_reduction_measures':candidate.proposed_reduction_measures,
            'proposal_status':'generated_unreviewed' if candidate.proposed_reduction_measures else 'no_proposal',
            'citation_chunk_ids':candidate.citation_chunk_ids,
            'evidence':[evidence[cid] for cid in candidate.citation_chunk_ids],
            'grounding_verified':False,'safety_assessed':False})
    return {'contract_version':'draft-quality-review-v1','run_id':run['run_id'],
        'work_text':run['work_text'],'model_name':run['model_name'],'prompt_version':run['prompt_version'],
        'items':items,'assessment_created':False,'model_called':False,
        'notice':'실제 생성된 미검증 제안과 인용 자료입니다. 인용 연결은 대책의 근거 충실성·안전성 검증이 아닙니다. 대책 없음은 대책 불필요를 뜻하지 않습니다.'}


def review_csv(packet):
    fields=['run_id','model_name','prompt_version','work_text','candidate_index','hazard',
            'suggested_current_measures','proposed_reduction_measures','proposal_status',
            'citation_chunk_ids','evidence','grounding_verified','safety_assessed']
    output=io.StringIO(newline='')
    writer=csv.DictWriter(output,fieldnames=fields,quoting=csv.QUOTE_ALL,lineterminator='\r\n')
    writer.writeheader()
    for item in packet['items']:
        row={**{key:packet[key] for key in fields[:4]},**item}
        writer.writerow({key:safe_cell(json.dumps(row[key],ensure_ascii=False)
            if isinstance(row[key],list) else row[key]) for key in fields})
    return output.getvalue().encode('utf-8-sig')
