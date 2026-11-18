import copy
import pytest
from pydantic import ValidationError
from app.errors import DomainError
from app.kpi_compare import Comparison, compare, csv_report
from test_kpi_funnel import row
from test_access_api import access,auth
from test_step_events import send


def request():
    return dict(protocol_version='observed-ui-v1',
        before=dict(from_ts=100,to_ts=200,flow_version='assessment-v3-verification',ui_version='old'),
        after=dict(from_ts=200,to_ts=300,flow_version='assessment-v3-verification',ui_version='new'))


def trial(attempt,completed=False,active=100):
    result=[]
    for index,step in enumerate(['task_input','hazard_search','draft_review','assessment_review'] if completed else ['task_input'],1):
        e=row();e.update(attempt_id=attempt,event_index=index,step_id=step,step_visit_id=step,
                         event_type='step_enter',active_ms=active)
        result.append(e)
    if completed:result.append({**result[-1],'event_index':5,'event_type':'flow_complete'})
    return result


def test_observed_rates_deltas_and_latest_cumulative_activity():
    old=trial('old',True,100)+trial('open',False,300)
    new=trial('new',True,50)
    r=compare(Comparison.model_validate(request()),old,new)
    assert r['completion_delta_percentage_points']==50
    assert r['steps'][0]['median_activity_delta_ms']==-150
    assert r['before']['observed_started_attempts']==2
    assert r['after']['observed_started_attempts']==1
    assert r['kpi4_or_5_verified'] is False and r['field_effect_proven'] is False
    assert r['automatic_dropout_inference'] is False
    assert len(csv_report(r).splitlines())==5


def test_empty_and_truncated_histories_are_not_zero_percent_success():
    r=compare(Comparison.model_validate(request()),[],trial('new'))
    assert r['status']=='insufficient_observations' and r['completion_delta_percentage_points'] is None
    assert 'insufficient_observations' in csv_report(r)
    assert 'before_ui_version' in csv_report(r)
    edit=trial('edit',True)[2:]
    r=compare(Comparison.model_validate(request()),edit,trial('new',True))
    assert r['before']['observed_started_attempts']==0 and r['before']['completion_percent'] is None
    assert r['status']=='insufficient_observations'


def test_same_attempt_cannot_be_counted_as_independent_groups():
    with pytest.raises(DomainError) as exc:
        compare(Comparison.model_validate(request()),trial('same'),trial('same'))
    assert exc.value.code=='KPI_ATTEMPT_OVERLAP'


@pytest.mark.parametrize('kind',['group','contract','legacy','interval','overlap','bool'])
def test_comparison_design_validation(kind):
    p=request()
    if kind=='group':p['after']['flow_version']='assessment-v3-internal-roleplay'
    if kind=='contract':p['after']['flow_version']='tbm-v4-verification'
    if kind=='legacy':p['before']['flow_version']=p['after']['flow_version']='assessment-v2-verification'
    if kind=='interval':p['after']['to_ts']=p['after']['from_ts']
    if kind=='overlap':p['after'].update(ui_version='old',from_ts=150)
    if kind=='bool':p['before']['from_ts']=True
    with pytest.raises(ValidationError):Comparison.model_validate(p)


def test_api_permission_exact_filters_and_csv(access):
    client,store,*_,tokens=access
    stamp=int(store.clock());p=request()
    p['before'].update(from_ts=stamp-10,to_ts=stamp+10)
    p['after'].update(from_ts=stamp-10,to_ts=stamp+10)
    for i,ui in enumerate(['old','new']):
        assert send(access,event_id=f'comparison-{i}',attempt_id=f'compare-{i}',step_id='task_input',
                    flow_version='assessment-v3-verification',ui_version=ui).status_code==200
    path='/api/v1/admin/kpi/funnel/compare'
    assert client.post(path,json=p).status_code==401
    assert client.post(path,json=p,headers=auth(tokens,'worker')).status_code==403
    r=client.post(path,json=p,headers=auth(tokens));assert r.status_code==200,r.text
    assert r.json()['before']['observed_started_attempts']==1
    assert r.json()['after']['observed_started_attempts']==1
    assert r.headers['cache-control']=='no-store'
    r=client.post(path+'.csv',json=p,headers=auth(tokens))
    assert r.status_code==200 and r.text.lstrip('\ufeff').startswith('step_id,')
    # Unrelated records cannot contaminate the exact UI cohort.
    assert send(access,event_id='unrelated',attempt_id='unrelated',ui_version='other').status_code==200
    assert client.post(path,json=p,headers=auth(tokens)).json()['after']['observed_started_attempts']==1


def test_comparison_and_csv_identify_reported_completion_with_missing_order():
    import csv
    import io
    old=trial('old',True)
    old[0],old[1]={**old[1],'event_index':1},{**old[0],'event_index':2}
    r=compare(Comparison.model_validate(request()),old,trial('new',True))
    assert r['before']['observed_completed_started_attempts']==0
    assert r['before']['reported_completions_without_ordered_path']==1
    assert r['after']['observed_completed_started_attempts']==1
    records=list(csv.DictReader(io.StringIO(csv_report(r).lstrip('\ufeff'))))
    assert all(row['counting_version']=='ordered-step-entry-v2' for row in records)
    assert all(row['before_reported_completions_without_ordered_path']=='1' for row in records)
    assert all(row['after_reported_completions_without_ordered_path']=='0' for row in records)


# Measurement administration is now developer-only; normal actor collection remains unchanged.
from test_access_api import auth as _role_auth
def auth(tokens,name="developer"):
    return _role_auth(tokens,name)
