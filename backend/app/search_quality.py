"""Descriptive search diagnostics; never infer relevance or approve measures."""


def candidate_trace(raw_items, groups, eligible, selected):
    selected_ids={g['representative_document_id'] for g in selected}
    eligible_ids={g['representative_document_id'] for g in eligible}
    membership={s['document_id']:g for g in groups for s in g['supporting_documents']}
    rows=[]
    for rank,doc in enumerate(raw_items,1):
        group=membership[doc['document_id']]
        representative=group['representative_document_id']
        rows.append({'document_id':doc['document_id'],'raw_rank':rank,
                     'representative_document_id':representative,
                     'disposition':'selected_group' if representative in selected_ids else
                                   'excluded_by_user' if representative not in eligible_ids else 'candidate_limit'})
    return {'scope':'retrieved_pool_only','unretrieved_documents_evaluated':False,
            'relevance_evaluated':False,'raw_document_count':len(raw_items),
            'duplicate_document_count':len(raw_items)-len(groups),
            'largest_group_document_count':max((len(g['supporting_documents']) for g in groups),default=0),
            'documents':rows}


def evidence_guidance(bundle):
    missing=[name for name in ('current_measure','additional_measure')
             if bundle[name+'_evidence_status']=='not_found_in_pool']
    return {'scope':'retrieved_pool_only','missing_fields':missing,
            'condition_alignment':'unreviewed','automatic_adoption_allowed':False,
            'actions':['inspect_sources','edit_manually','refine_query'],
            'notice':'검색된 자료에서 해당 대책을 확인하지 못했습니다. 전체 자료에 없다는 뜻은 아닙니다.' if missing else
                     '참고 대책이 검색되었습니다. 현재 작업조건의 적합성은 검토되지 않았습니다.'}
