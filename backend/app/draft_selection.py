"""Never silently discard explicitly selected company hazards when a model omits them."""
from .models import GroundedCandidate
from .errors import DomainError

SOURCE_LABEL='[원본 참고·AI 미생성] '


def preserve_selection(repo,result,evidence):
    if len(evidence)<2:return result
    fields=repo.source_measure_items([e['chunk_id'] for e in evidence])
    covered={cid for candidate in result.candidates for cid in candidate.citation_chunk_ids}
    groups={}
    for source in evidence:
        cid=source['chunk_id'];row=fields.get(cid)
        if row and row['hazard']:
            key=' '.join(row['hazard'].split())
            group=groups.setdefault(key,{'hazard':row['hazard'],'ids':[]})
            group['ids'].append(cid)
        elif cid not in covered:
            raise DomainError('DRAFT_SELECTION_INCOMPLETE','선택한 자료 일부가 초안에 반영되지 않았습니다. 항목을 줄여 다시 생성해 주세요.',422)
    represented=set()
    for candidate in result.candidates:
        matching=[key for key,group in groups.items() if set(candidate.citation_chunk_ids).intersection(group['ids'])]
        if matching:
            exact=' '.join(candidate.hazard.split())
            represented.add(exact if exact in matching else matching[0])
    additions=[]
    for key,group in groups.items():
        if key not in represented:
            additions.append(GroundedCandidate(hazard=SOURCE_LABEL+group['hazard'],citation_chunk_ids=group['ids'],
                suggested_current_measures=None,proposed_reduction_measures=[]))
    if len(result.candidates)+len(additions)>30:
        raise DomainError('DRAFT_SELECTION_INCOMPLETE','선택 항목과 초안 후보가 한도를 초과했습니다.',422)
    return result.model_copy(update={'candidates':[*result.candidates,*additions]})
