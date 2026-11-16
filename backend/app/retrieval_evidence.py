"""Direct call to pinned analyst evidence code, adapted to the existing API IDs."""
import copy
import json
from pathlib import Path
from .e5_search import reviewed_module
from .errors import DomainError

ANALYST_COMMIT='e0a585016a92705ee03ae87a5f6acae3b4e5bb68'
EVIDENCE_BLOB='f1a0ca250528d0c796925cd52f5a92e5c8235bbe'
module=reviewed_module(Path(__file__).parent/'vendor/analyst_evidence.py',EVIDENCE_BLOB,'_analyst_evidence')


def build_evidence(query,group,documents):
    try:
        canonical=copy.deepcopy(group)
        canonical['supporting_documents']=[{'document_id':d['document_id'],'rank':d['rank'],
            'score':d['score'],'source_ids':d['source_ids']} for d in documents]
        originals={d['document_id']:copy.deepcopy(d) for d in documents}
        result=module.build_bundle({'query':query,'method':'dense-b','retrieved_documents':len(documents),
            'candidates':[canonical]},originals)['candidates'][0]
        if result['approved'] is not False or result['human_review_required'] is not True or result['review_status']!='pending':
            raise ValueError('Unexpected review state')
        if any(value is not None for value in result['draft'].values()):raise ValueError('Unexpected generated content')
        if [r['document_id'] for r in result['reference_documents']]!=[d['document_id'] for d in documents]:
            raise ValueError('Reference order differs')
        for field in ('reference_documents','current_measure_candidates','additional_measure_candidates'):
            for row in result[field]:
                doc=originals[row['document_id']]
                if row['source_ids']!=doc['source_ids']:raise ValueError('Source IDs differ')
                row.update(document_uid=doc['document_uid'],source_records=copy.deepcopy(doc['source_records']),
                    citation_chunk_id=doc['citation_chunk_id'],catalog_id=doc['catalog_id'])
        json.dumps(result,allow_nan=False)
        return result
    except (KeyError,IndexError,TypeError,ValueError) as exc:
        raise DomainError('INVALID_EVIDENCE_BUNDLE','검색 결과와 원본 근거 연결을 확인하세요.',502) from exc
