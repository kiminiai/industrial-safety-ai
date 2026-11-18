import copy
import pytest
from pydantic import ValidationError
from app.kpi_measurement import MeasurementPacket, calculate, csv_report
from test_access_api import access, auth, draft
from test_step_events import send


def quality(**changes):
    return dict(reference_version='ref-1',reviewer='reviewer-1',evidence_id='evidence-1',
        core_total=10,core_reflected=10,serious_total=2,serious_missed=0,measures_total=10,
        measures_unsuitable=0,serious_unsuitable=0,false_implemented=0,passed=True,**changes)


def packet():
    return dict(protocol_version='protocol-1',cohort='verification',as_of=1000,
        trials=[dict(trial_id='manual-1',pair_id='pair-1',scenario_version='scenario-1',method='manual',
                     outcome='completed',activity_seconds=[10]*6,quality=quality()),
                dict(trial_id='assisted-1',pair_id='pair-1',scenario_version='scenario-1',method='assisted',
                     outcome='completed',activity_seconds=[5]*6,quality=quality())],
        workflows=[dict(assessment_id='assessment-1',evidence_id='workflow-1',submitted_at=100,
            approved_at=200,rework_requests=2,review_completed=True,review_activity_seconds=30)],
        tbm=[dict(session_id='tbm-1',evidence_id='tbm-evidence',completed=True,
            preparation_activity_seconds=90,conditions_total=4,conditions_reflected=3,
            risks_total=2,risks_from_approved_version=1,approved_assessment_id='assessment-1',approved_assessment_version=1)],
        actions=[dict(action_id='action-1',evidence_id='action-evidence',due_at=500,reported_at=700,confirmed_at=800,
                      first_displayed_at=550,first_checked_at=600),
                 dict(action_id='action-2',evidence_id='action-evidence-2',due_at=500,reported_at=700)],
        permissions=[dict(test_id='permission-1',evidence_id='perm-evidence',authorized=False,state_changed=False)],
        traces=[dict(test_id='trace-1',evidence_id='trace-evidence',expected_assessment_id='assessment-1',
            expected_assessment_version=1,required_stages=['save','tbm'],
            stage_links={'save':['assessment-1',1],'tbm':['assessment-1',1]})])


def values(p):
    return {r['id']:r for r in calculate(MeasurementPacket.model_validate(p))['results']}


def test_all_seventeen_formulas_and_no_inferred_field_effect():
    p=packet();v=values(p)
    assert [v[i]['value'] for i in range(1,18)] == [100,0,0,30,50,2,100,30,90,75,50,50,50,100,0,0,100]
    assert v[13]['detail']['first_human_check_mean_seconds']==100
    assert v[13]['detail']['first_display_mean_seconds']==50
    report=calculate(MeasurementPacket.model_validate(p))
    assert report['field_effect_proven'] is False
    assert len(csv_report(report).splitlines())==18


def test_empty_data_is_unmeasured_not_zero_or_success():
    v=values(dict(protocol_version='empty',cohort='verification',as_of=1000))
    assert all(r['value'] is None and r['status']=='unmeasured' for r in v.values())


def test_pdf_display_delay_is_labeled_proxy_with_human_check_separate():
    p=packet()
    p['actions'][0]['first_checked_at']=None
    r=values(p)[13]
    assert r['value']==50 and r['measured_count']==1
    assert r['detail']['first_display_mean_seconds']==50
    assert r['detail']['unobserved_count']==1
    assert r['detail']['human_unchecked_count']==2
    assert r['detail']['first_human_check_mean_seconds'] is None
    assert r['detail']['basis']=='first_display_proxy_not_actual_human_discovery'


def test_ratios_weight_denominators_not_average_percentages():
    p=packet(); q=p['trials'][1]['quality'];q.update(core_total=100,core_reflected=50,passed=False)
    other=copy.deepcopy(p['trials'][1]);other.update(trial_id='assisted-2',pair_id='pair-2')
    other['quality'].update(core_total=1,core_reflected=1,serious_total=0)
    p['trials'].append(other)
    assert values(p)[1]['value']==50.495


@pytest.mark.parametrize('change', ['duplicate','wrong-count','critical-pass','future','negative','boolean','bad-reuse'])
def test_invalid_packets_do_not_produce_statistics(change):
    p=packet()
    if change=='duplicate':p['trials'].append(p['trials'][0])
    if change=='wrong-count':p['trials'][0]['quality']['core_reflected']=11
    if change=='critical-pass':p['trials'][0]['quality'].update(core_reflected=9,serious_missed=1)
    if change=='future':p['actions'][0]['confirmed_at']=1001
    if change=='negative':p['trials'][0]['activity_seconds'][0]=-1
    if change=='boolean':p['trials'][0]['activity_seconds'][0]=True
    if change=='bad-reuse':p['tbm'][0].pop('approved_assessment_version')
    with pytest.raises(ValidationError):MeasurementPacket.model_validate(p)


def test_nonmatching_quality_or_scenarios_are_excluded_from_reduction():
    for field in ('scenario_version','quality'):
        p=packet()
        if field=='quality':p['trials'][0]['quality']['reference_version']='different'
        else:p['trials'][0][field]='different'
        assert values(p)[5]['value'] is None
    p=packet();p['trials'][0]['activity_seconds']=[0]*6
    assert values(p)[5]['value'] is None


def test_missing_measurements_do_not_shrink_workflow_denominator():
    p=packet();p['workflows'].append(dict(assessment_id='a-2',evidence_id='e-2',submitted_at=100,review_completed=True))
    v=values(p);assert v[6]['value'] is None and v[8]['value'] is None
    assert v[7]['detail']['pending_count']==1


def test_wrong_trace_version_is_failure_and_report_is_not_confirmation():
    p=packet();p['traces'][0]['stage_links']['tbm'][1]=2
    assert values(p)[17]['value']==0
    p['actions'][0]['confirmed_at']=None
    assert values(p)[12]['value']==100


def test_api_auth_storage_immutable_and_csv(access):
    client,store,_,_,_,tokens=access
    assert client.post('/api/v1/admin/kpi/calculate',json=packet()).status_code==401
    assert client.post('/api/v1/admin/kpi/calculate',json=packet(),headers=auth(tokens,'worker')).status_code==403
    r=client.post('/api/v1/admin/kpi/calculate',json=packet(),headers=auth(tokens))
    assert r.status_code==200 and len(r.json()['results'])==17 and r.headers['cache-control']=='no-store'
    path='/api/v1/admin/kpi/packets/synthetic-1'
    assert client.put(path,json=packet(),headers=auth(tokens)).json()['duplicate'] is False
    assert client.put(path,json=packet(),headers=auth(tokens)).json()['duplicate'] is True
    changed=packet();changed['as_of']=1001
    assert client.put(path,json=changed,headers=auth(tokens)).status_code==409
    assert client.get(path,headers=auth(tokens)).json()['packet']==MeasurementPacket.model_validate(packet()).model_dump(mode='json')
    assert client.get(path,headers=auth(tokens,'worker')).status_code==403
    r=client.post('/api/v1/admin/kpi/calculate.csv',json=packet(),headers=auth(tokens))
    assert r.status_code==200 and len(r.text.lstrip('\ufeff').splitlines())==18


def test_attempt_link_requires_own_received_events_and_real_revision(access):
    client,store,_,_,_,tokens=access
    doc=draft(client,tokens,'saved')
    data=dict(attempt_id='attempt-001',assessment_id=doc['assessment_id'],assessment_version=doc['version'])
    path='/api/v1/telemetry/attempt-links'
    assert client.post(path,json=data,headers=auth(tokens,'worker')).status_code==409
    assert send(access).status_code==200
    assert client.post(path,json={**data,'assessment_version':999},headers=auth(tokens,'worker')).status_code==404
    r=client.post(path,json=data,headers=auth(tokens,'worker'));assert r.status_code==200,r.text
    assert r.json()['duplicate'] is False and r.json()['approval_verified'] is False
    assert client.post(path,json=data,headers=auth(tokens,'worker')).json()['duplicate'] is True
    assert client.post(path,json=data,headers=auth(tokens,'other')).status_code==409
    another=draft(client,tokens,'saved')
    assert client.post(path,json={**data,'assessment_id':another['assessment_id']},headers=auth(tokens,'worker')).status_code==409
    r=client.get('/api/v1/admin/telemetry/attempt-links',headers=auth(tokens))
    assert r.status_code==200 and len(r.json()['items'])==1 and 'user_id' not in r.json()['items'][0]


# Measurement administration is now developer-only; normal actor collection remains unchanged.
from test_access_api import auth as _role_auth
def auth(tokens,name="developer"):
    return _role_auth(tokens,name)
