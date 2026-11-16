"""Missing evidence and user exclusion must not be confused with source coverage."""
import pytest

from test_e5_candidates import bundle, provider
from app.risk_candidate_api import RiskCandidateRequest, risk_candidates
import app.risk_candidate_api as api


@pytest.mark.parametrize('missing',[None,'','  ','미기재',' NaN ','none','null'])
@pytest.mark.parametrize('field',['current_measure','additional_measure'])
def test_representative_missing_uses_analyst_semantics_but_keeps_other_sources(bundle,monkeypatch,missing,field):
    repo,_,_=bundle
    search=provider(bundle)
    retrieve=api.retrieve
    def changed(*args,**kwargs):
        result=retrieve(*args,**kwargs)
        result['items'][0]['metadata'][field]=missing
        return result
    monkeypatch.setattr(api,'retrieve',changed)
    item=risk_candidates(repo,search,RiskCandidateRequest(query='synthetic'))['items'][0]
    assert item['metadata'][field]==missing
    assert item['supporting_documents'][0]['metadata'][field]==missing
    assert 'REPRESENTATIVE_'+field.upper()+'_MISSING' in item['review_flags']
    assert field.upper()+'_NOT_FOUND_IN_POOL' not in item['review_flags']
    assert item['evidence_bundle'][field+'_evidence_status']=='available'
    assert len(item['evidence_bundle'][field+'_candidates'])==2
    assert item['evidence_bundle']['approved'] is False


def test_group_missing_is_scoped_and_does_not_rewrite_documents_or_ranking(bundle,monkeypatch):
    repo,_,_=bundle
    search=provider(bundle)
    original=risk_candidates(repo,search,RiskCandidateRequest(query='synthetic'))
    retrieve=api.retrieve
    def changed(*args,**kwargs):
        result=retrieve(*args,**kwargs)
        for document in result['items'][:3]:
            document['metadata']['current_measure']='미기재'
            document['metadata']['additional_measure']=None
        return result
    monkeypatch.setattr(api,'retrieve',changed)
    output=risk_candidates(repo,search,RiskCandidateRequest(query='synthetic'))
    item=output['items'][0]
    assert {'CURRENT_MEASURE_NOT_FOUND_IN_POOL','ADDITIONAL_MEASURE_NOT_FOUND_IN_POOL'} <= set(item['review_flags'])
    assert output['items'][1]['review_flags']==['CONDITION_ALIGNMENT_UNREVIEWED']
    for old,new in zip(original['items'],output['items'],strict=True):
        for key in ('candidate_id','rank','source_ids','source_records','citation_chunk_id'):
            assert old[key]==new[key]
    assert item['evidence_bundle']['draft']=={'current_measure':None,'additional_measure':None,'llm_suggestion':None}
    assert output['quality_validated'] is False
    assert output['no_results_reason'] is None


def test_empty_search_and_all_excluded_results_have_distinct_reasons(bundle):
    repo,_,_=bundle
    search=provider(bundle)
    empty=risk_candidates(repo,search,RiskCandidateRequest(query='empty'))
    assert empty['state']=='no_results'
    assert empty['no_results_reason']=='no_retrieved_documents'
    first=risk_candidates(repo,search,RiskCandidateRequest(query='synthetic'))
    excluded=[item['candidate_id'] for item in first['items']]
    second=risk_candidates(repo,search,RiskCandidateRequest(query='synthetic',
        expected_search_fingerprint=first['search_fingerprint'],excluded_candidate_ids=excluded))
    excluded += [item['candidate_id'] for item in second['items']]
    last=risk_candidates(repo,search,RiskCandidateRequest(query='synthetic',
        expected_search_fingerprint=first['search_fingerprint'],excluded_candidate_ids=excluded))
    assert last['state']=='no_results'
    assert last['no_results_reason']=='all_candidates_excluded'
    assert last['counts']['raw_retrieved_documents']>0
    assert last['counts']['unique_risks_in_pool']>0


def test_source_text_is_not_treated_as_missing_based_on_keyword_substrings(bundle,monkeypatch):
    repo,_,_=bundle
    search=provider(bundle)
    retrieve=api.retrieve
    text='미기재 항목을 작업 전에 확인한다'
    def changed(*args,**kwargs):
        result=retrieve(*args,**kwargs)
        result['items'][0]['metadata']['current_measure']=text
        return result
    monkeypatch.setattr(api,'retrieve',changed)
    item=risk_candidates(repo,search,RiskCandidateRequest(query='synthetic'))['items'][0]
    assert 'REPRESENTATIVE_CURRENT_MEASURE_MISSING' not in item['review_flags']
    assert item['evidence_bundle']['current_measure_candidates'][0]['text']==text
