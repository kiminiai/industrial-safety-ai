import copy
import pytest
from scripts.compare_external_references import compare_snapshots


def snapshot():
    return {'backend_commit':'synthetic','rows':[{'id':'q1','query':'합성 대차 조건','cohort':'new_backend_acceptance',
        'response':{'contract_version':'risk-candidates-v1','query':'합성 대차 조건','search_fingerprint':'a'*64,
            'snapshot_id':'before','items':[{'candidate_id':'candidate','rank':1,'representative_document_id':'synthetic-doc'}],
            'external_references':{'items':[]}}}]}


def test_observed_links_do_not_become_quality_scores_or_changed_company_rank():
    before=snapshot();after=copy.deepcopy(before)
    after['rows'][0]['response']['external_references']['items']=[{'reference_id':'synthetic-reference'}]
    after['rows'][0]['response']['snapshot_id']='after'
    result=compare_snapshots(before,after);row=result['rows'][0]
    assert result['comparison_valid'] and result['all_company_responses_unchanged']
    assert row['before_external_source_count']==0 and row['after_external_source_count']==1
    assert row['human_relevance_0_1_2'] is None and row['condition_applicability'] is None
    assert not result['precision_at_5_remeasured'] and not result['safety_validated']


@pytest.mark.parametrize('change',['rank','version','removal','text'])
def test_actual_regressions_and_changed_models_are_reported(change):
    before=snapshot();after=copy.deepcopy(before);body=after['rows'][0]['response']
    if change=='rank':body['items'][0]['rank']=2
    elif change=='version':body['search_fingerprint']='b'*64
    elif change=='text':body['items'][0]['metadata']={'additional_measure':'changed'}
    else:
        before['rows'][0]['response']['external_references']['items']=[{'reference_id':'old'}]
    result=compare_snapshots(before,after);row=result['rows'][0]
    if change=='version':assert not result['comparison_valid']
    elif change=='removal':assert row['removed_external_reference_ids']==['old']
    else:assert not result['all_company_responses_unchanged']
    if change=='rank':assert row['company_ranking_changed']


@pytest.mark.parametrize('change',['query','cohort','duplicate','missing','body_query'])
def test_unpaired_or_relabelled_results_are_not_compared(change):
    before=snapshot();after=copy.deepcopy(before)
    if change in ('query','cohort'):after['rows'][0][change]='different'
    elif change=='duplicate':after['rows'].append(copy.deepcopy(after['rows'][0]))
    elif change=='body_query':after['rows'][0]['response']['query']='different'
    else:after['rows']=[]
    with pytest.raises(ValueError):compare_snapshots(before,after)
