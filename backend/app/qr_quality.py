"""Conservative QR-only equipment guard; no source rewriting or safety verdict."""
import copy
import re

PATTERNS = {
    'conveyor': r'컨베이어|컨베어',
    'forklift': r'지게차',
    'rolltainer': r'롤테이너|롤테이너',
    'handcart': r'수동\s*(?:운반\s*)?대차|핸드카트|손수레',
    'pallet_truck': r'핸드\s*(?:파레트|팔레트)|핸드\s*트럭',
}

def equipment_guard(body, query):
    found=[name for name,pattern in PATTERNS.items() if re.search(pattern,query)]
    # Ambiguous multi-equipment or negative statements require human clarification.
    if len(found)!=1 or re.search(r'없음|사용하지|사용\s*안|아님|제외',query):return body
    pattern=PATTERNS[found[0]]
    def matches(row):
        evidence=row.get('evidence') or {}
        text=' '.join(str(v) for v in [row.get('risk_factor',''),row.get('metadata',{}),evidence.get('metadata',{})])
        return bool(re.search(pattern,text))
    result=copy.deepcopy(body)
    original=result.get('items',[])
    kept=[x for x in original if matches(x) and all(matches(d) for d in x.get('supporting_documents',[]))]
    removed=[x for x in original if x not in kept]
    if not removed:return body
    result['items']=kept
    for rank,row in enumerate(kept,1):row['rank']=rank
    result.setdefault('counts',{})['returned_candidates']=len(kept)
    result['state']='results' if kept else 'no_results'
    if not kept:result['no_results_reason']='qr_equipment_evidence_not_found'
    result['qr_equipment_guard']={'requested':found[0],'withheld_count':len(removed),'scope':'existing_top5_only','source_unchanged':True,'relevance_validated':False}
    removed_ids={x.get('representative_document_id',x.get('document_id')) for x in removed}
    for row in result.get('diagnostics',{}).get('documents',[]):
        if row.get('representative_document_id') in removed_ids:row['disposition']='qr_equipment_mismatch'
    result.setdefault('review_flags',[]).append('QR_EQUIPMENT_EVIDENCE_WITHHELD')
    return result
