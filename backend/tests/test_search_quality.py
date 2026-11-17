from test_e5_candidates import bundle,provider
from app.risk_candidate_api import RiskCandidateRequest,risk_candidates
from app.search_quality import evidence_guidance


def test_trace_separates_grouping_limit_and_exclusion(bundle):
    repo,_,_=bundle;p=provider(bundle)
    first=risk_candidates(repo,p,RiskCandidateRequest(query='test'))
    trace=first['diagnostics']
    assert trace['raw_document_count']==9
    assert trace['duplicate_document_count']==2
    assert trace['largest_group_document_count']==3
    assert [r['raw_rank'] for r in trace['documents']]==list(range(1,10))
    assert [r['disposition'] for r in trace['documents']][-2:]==['candidate_limit']*2
    excluded=first['items'][0]['candidate_id']
    second=risk_candidates(repo,p,RiskCandidateRequest(query='test',expected_search_fingerprint=first['search_fingerprint'],excluded_candidate_ids=[excluded]))
    assert [r['disposition'] for r in second['diagnostics']['documents']][:3]==['excluded_by_user']*3
    assert first['search_fingerprint']==second['search_fingerprint']
    assert trace['unretrieved_documents_evaluated'] is False


def test_no_results_has_empty_diagnostics(bundle):
    out=risk_candidates(bundle[0],provider(bundle),RiskCandidateRequest(query='empty'))
    assert out['diagnostics']['documents']==[]
    assert out['diagnostics']['largest_group_document_count']==0


def test_pool_guidance_never_claims_whole_corpus_absence_or_approval():
    g=evidence_guidance({'current_measure_evidence_status':'available','additional_measure_evidence_status':'not_found_in_pool'})
    assert g['missing_fields']==['additional_measure']
    assert g['automatic_adoption_allowed'] is False
    assert g['condition_alignment']=='unreviewed'
    assert '전체 자료에 없다는 뜻은 아닙니다' in g['notice']
    assert evidence_guidance({'current_measure_evidence_status':'available','additional_measure_evidence_status':'available'})['missing_fields']==[]
