from app.kpi_funnel import aggregate
from test_access_api import access, auth
from test_step_events import send


def row(**changes):
    return dict(user_id='synthetic-worker',attempt_id='attempt-1',flow_id='assessment',
        flow_version='assessment-v3-verification',ui_version='ui-1',step_visit_id='visit-1',
        step_id='input',event_index=1,event_type='step_progress',outcome='open',
        active_ms=1000,wait_ms=2000,elapsed_ms=4000,**changes)


def test_latest_cumulative_value_and_revisit_are_not_double_counted():
    first=row();last={**first,'event_index':2,'active_ms':3000}
    revisit={**last,'step_visit_id':'visit-2','event_index':3,'active_ms':500}
    report=aggregate([last,first,revisit],[])['items'][0]
    assert report['activity_excluding_wait_ms']==3500 and report['visits']==2
    assert report['status']=='open_or_unknown' and report['complete_history_verified'] is False


def test_reference_tbm_contract_keeps_legacy_separate_and_requires_ordered_path():
    from app.kpi_funnel import summarize_funnel
    rows=[]
    for index,step in enumerate(('tbm_reference_conditions','tbm_reference_sources','tbm_reference_review'),1):
        e=row();e.update(flow_id='tbm',flow_version='tbm-reference-v1-verification',
            step_id=step,step_visit_id=f'ref-{index}',event_index=index,event_type='step_enter',outcome='open')
        rows.append(e)
    rows.append({**rows[-1],'event_index':4,'event_type':'flow_complete','outcome':'completed'})
    result=summarize_funnel(rows)
    assert result['cohorts'][0]['observed_completed_started_attempts']==1
    assert aggregate(rows,[])['items'][0]['activity_basis']=='visible_focused_nonwaiting'
    from app.kpi_compare import Window,Comparison
    from pydantic import ValidationError
    import pytest
    left=Window(from_ts=1,to_ts=2,flow_version='tbm-reference-v1-verification',ui_version='before')
    right=Window(from_ts=3,to_ts=4,flow_version='tbm-reference-v1-verification',ui_version='after')
    assert Comparison(protocol_version='synthetic',before=left,after=right)
    with pytest.raises(ValidationError):
        Comparison(protocol_version='synthetic',before=left,after=right.model_copy(update={'flow_version':'tbm-v4-verification'}))


def test_legacy_overlap_not_naively_subtracted_and_workers_not_merged():
    a=row();a['flow_version']='assessment-v2-verification'
    b={**a,'user_id':'other-worker'}
    report=aggregate([a,b],[])
    assert len(report['items'])==2
    assert all(r['activity_excluding_wait_ms'] is None for r in report['items'])


def test_funnel_admin_only_exact_version_and_range(access):
    client,store,*_,tokens=access
    assert send(access,flow_version='assessment-v3-verification').status_code==200
    now=int(store.clock());query=dict(from_ts=now-100,to_ts=now+100,flow_version='assessment-v3-verification',ui_version='5e29e44')
    path='/api/v1/admin/kpi/funnel'
    assert client.get(path,params=query,headers=auth(tokens,'worker')).status_code==403
    r=client.get(path,params=query,headers=auth(tokens));assert r.status_code==200,r.text
    assert len(r.json()['items'])==1
    assert client.get(path,params={**query,'ui_version':'other'},headers=auth(tokens)).json()['items']==[]
    assert client.get(path,params={**query,'to_ts':now-101},headers=auth(tokens)).status_code==422


def test_tbm_v4_keeps_nonwaiting_activity_without_reclassifying_legacy_versions():
    rows=[]
    for version in ('tbm-v1-verification','tbm-v3-verification','tbm-v4-verification','tbm-v5-verification'):
        value=row();value.update(flow_id='tbm',flow_version=version,attempt_id=version)
        rows.append(value)
    results={r['flow_version']:r for r in aggregate(rows,[])['items']}
    assert results['tbm-v1-verification']['activity_excluding_wait_ms'] is None
    assert results['tbm-v3-verification']['activity_excluding_wait_ms']==1000
    assert results['tbm-v4-verification']['activity_excluding_wait_ms']==1000
    assert results['tbm-v5-verification']['activity_excluding_wait_ms'] is None


def test_tbm_version_filter_never_pools_legacy_and_current_attempts(access):
    client,store,*_,tokens=access
    for i,version in enumerate(('tbm-v1-verification','tbm-v3-verification','tbm-v4-verification')):
        assert send(access,event_id=f'tbm-version-{i}',attempt_id=f'tbm-attempt-{i}',flow_id='tbm',
                    flow_version=version,step_id='tbm_education_review' if i==2 else 'c').status_code==200
    stamp=int(store.clock())
    for version in ('tbm-v1-verification','tbm-v3-verification','tbm-v4-verification'):
        params=dict(from_ts=stamp-100,to_ts=stamp+100,flow_version=version,ui_version='5e29e44')
        response=client.get('/api/v1/admin/kpi/funnel',params=params,headers=auth(tokens))
        assert response.status_code==200,response.text
        assert [r['flow_version'] for r in response.json()['items']]==[version]


def test_new_funnel_denominator_excludes_edits_and_latest_visit_values_only():
    from app.kpi_funnel import summarize_funnel
    def value(attempt,index,step,type='step_enter',visit=None,active=0):
        event=row();event.update(attempt_id=attempt,event_index=index,step_id=step,event_type=type,
                                 step_visit_id=visit or step,active_ms=active)
        return event
    rows=[value('new',1,'task_input',active=10),value('new',2,'task_input','step_progress',active=30),
          value('new',3,'hazard_search'),value('new',4,'draft_review'),
          value('new',5,'assessment_review'),value('new',6,'assessment_review','flow_complete'),
          value('open',1,'task_input',active=50),value('edit',1,'draft_review'),
          value('edit',2,'assessment_review','flow_complete')]
    result=summarize_funnel(rows);cohort=result['cohorts'][0]
    assert cohort['observed_started_attempts']==2 and cohort['observed_completed_started_attempts']==1
    assert cohort['attempts_without_observed_start']==1 and cohort['completion_percent']==50
    assert cohort['steps'][0]['reached_attempts']==2 and cohort['steps'][0]['conversion_percent']==50
    assert cohort['steps'][0]['median_reported_nonwaiting_active_ms']==40
    assert cohort['steps'][0]['not_observed_advancing']==1
    assert result['automatic_dropout_inference'] is False and result['quality_passed'] is None


def test_funnel_summary_versions_and_reverse_order_are_never_inferred():
    from app.kpi_funnel import summarize_funnel
    start=row();start.update(flow_id='tbm',flow_version='tbm-v4-verification',step_id='tbm_basic_info',event_index=2)
    previous={**start,'event_index':1,'step_id':'tbm_work_info'}
    old={**start,'attempt_id':'old','flow_version':'tbm-v3-verification'}
    result=summarize_funnel([previous,start,old])['cohorts']
    current=next(c for c in result if c['flow_version']=='tbm-v4-verification')
    assert current['steps'][0]['advanced_attempts']==0
    assert next(c for c in result if c['flow_version']=='tbm-v3-verification')['supported'] is False


def test_api_adds_funnel_summary_without_changing_raw_attempts(access):
    client,store,*_,tokens=access
    assert send(access,flow_version='assessment-v3-verification',step_id='task_input').status_code==200
    stamp=int(store.clock());response=client.get('/api/v1/admin/kpi/funnel',params=dict(
        from_ts=stamp-10,to_ts=stamp+10,flow_version='assessment-v3-verification',ui_version='5e29e44'),headers=auth(tokens))
    assert response.status_code==200
    assert len(response.json()['items'])==1
    assert response.json()['funnel_summary']['cohorts'][0]['observed_started_attempts']==1


def journey(index, step, kind='step_enter', **changes):
    return {**row(), 'event_index': index, 'step_id': step, 'step_visit_id': f'visit-{step}-{index}',
            'event_type': kind, 'active_ms': 10, **changes}


def test_steps_before_start_and_skipped_steps_do_not_become_ordered_conversions():
    from app.kpi_funnel import summarize_funnel
    data = [journey(1, 'hazard_search'), journey(2, 'draft_review'),
            journey(3, 'task_input'), journey(4, 'assessment_review'),
            journey(5, 'assessment_review', 'flow_complete')]
    report = summarize_funnel(data)['cohorts'][0]
    assert [s['reached_attempts'] for s in report['steps']] == [1, 0, 0, 0]
    assert report['observed_completed_started_attempts'] == 0
    assert report['reported_complete_started_attempts'] == 1
    assert report['reported_completions_without_ordered_path'] == 1


def test_revisit_can_complete_ordered_path_and_arrival_order_does_not_change_result():
    from app.kpi_funnel import summarize_funnel
    data = [journey(1, 'hazard_search', active_ms=900), journey(2, 'task_input'),
            journey(3, 'draft_review'), journey(4, 'hazard_search', active_ms=20),
            journey(5, 'draft_review'), journey(6, 'assessment_review'),
            journey(7, 'assessment_review', 'flow_complete', step_visit_id='visit-assessment_review-6')]
    result = summarize_funnel(data)
    assert result == summarize_funnel(list(reversed(data)))
    report = result['cohorts'][0]
    assert report['observed_completed_started_attempts'] == 1
    assert report['reported_completions_without_ordered_path'] == 0
    assert report['steps'][1]['median_reported_nonwaiting_active_ms'] == 20


def test_wrong_step_completion_cannot_finish_final_review():
    from app.kpi_funnel import summarize_funnel
    data = [journey(i, step) for i, step in enumerate(
        ['task_input', 'hazard_search', 'draft_review', 'assessment_review'], 1)]
    data.append(journey(5, 'draft_review', 'flow_complete'))
    report = summarize_funnel(data)['cohorts'][0]
    assert report['steps'][-1]['advanced_attempts'] == 0
    assert report['completion_percent'] == 0
    assert report['reported_complete_started_attempts'] == 1


def test_tbm_requires_its_own_ordered_path_and_preserves_raw_attempt_history():
    from app.kpi_funnel import summarize_funnel
    data = [journey(1, 'tbm_work_info'), journey(2, 'tbm_basic_info'),
            journey(3, 'tbm_education_review'), journey(4, 'tbm_education_review', 'flow_complete')]
    data = [{**e, 'flow_id': 'tbm', 'flow_version': 'tbm-v4-verification'} for e in data]
    report = summarize_funnel(data)['cohorts'][0]
    assert [s['reached_attempts'] for s in report['steps']] == [1, 0, 0]
    # The unmodified raw report still exposes the reported completion for reconciliation.
    assert aggregate(data, [])['items'][0]['status'] == 'completed'


def test_api_ordered_summary_retains_original_events_and_reported_completion(access):
    client, store, *_, tokens = access
    for index, step in enumerate(['hazard_search','task_input','draft_review','assessment_review'], 1):
        assert send(access,event_id=f'ordered-{index}',event_index=index,step_id=step,
                    step_visit_id=f'ordered-visit-{index}',flow_version='assessment-v3-verification').status_code==200
    assert send(access,event_id='ordered-5',event_index=5,step_id='assessment_review',
                step_visit_id='ordered-visit-4',flow_version='assessment-v3-verification',
                event_type='flow_complete',outcome='completed').status_code==200
    now=int(store.clock());params=dict(from_ts=now-10,to_ts=now+10,
        flow_version='assessment-v3-verification',ui_version='5e29e44')
    before=client.get('/api/v1/admin/telemetry/events',params=params,headers=auth(tokens)).json()
    response=client.get('/api/v1/admin/kpi/funnel',params=params,headers=auth(tokens))
    assert response.status_code==200
    summary=response.json()['funnel_summary']
    assert summary['counting_version']=='ordered-step-entry-v2'
    assert summary['cohorts'][0]['reported_completions_without_ordered_path']==1
    assert response.json()['items'][0]['status']=='completed'
    assert client.get('/api/v1/admin/telemetry/events',params=params,headers=auth(tokens)).json()==before


# Measurement administration is now developer-only; normal actor collection remains unchanged.
from test_access_api import auth as _role_auth
def auth(tokens,name="developer"):
    return _role_auth(tokens,name)
