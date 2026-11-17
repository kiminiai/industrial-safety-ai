from app.kpi_funnel import aggregate
from test_access_api import access, auth
from test_step_events import send


def row(**changes):
    return dict(user_id='synthetic-worker',attempt_id='attempt-1',flow_id='assessment',
        flow_version='assessment-v3-verification',ui_version='ui-1',step_visit_id='visit-1',
        step_id='input',event_index=1,event_type='step_progress',outcome='open',
        active_ms=1000,wait_ms=2000,**changes)


def test_latest_cumulative_value_and_revisit_are_not_double_counted():
    first=row();last={**first,'event_index':2,'active_ms':3000}
    revisit={**last,'step_visit_id':'visit-2','event_index':3,'active_ms':500}
    report=aggregate([last,first,revisit],[])['items'][0]
    assert report['activity_excluding_wait_ms']==3500 and report['visits']==2
    assert report['status']=='open_or_unknown' and report['complete_history_verified'] is False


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
