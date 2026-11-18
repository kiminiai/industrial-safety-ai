import copy
import json

import pytest
from pydantic import ValidationError

from app.writing_observation import ACTIVITIES, ObservationBatch, prepare
from scripts.prepare_writing_observations import MAX_BYTES, convert, main


def record():
    segments=[dict(state='active',activity=name,started_at_ms=1000+i*1000,ended_at_ms=2000+i*1000)
              for i,name in enumerate(ACTIVITIES)]
    segments += [dict(state='waiting',started_at_ms=7000,ended_at_ms=9000),
                 dict(state='inactive',started_at_ms=9000,ended_at_ms=10000)]
    return dict(participant_id='P01',observer_id='observer-1',evidence_id='recording-1',
        observation_method='screen_recording',method_label='safemate',
        trial=dict(trial_id='trial-1',pair_id='pair-1',scenario_version='scenario-A-v1',
                   method='assisted',outcome='completed'),
        started_at_ms=1000,ended_at_ms=10000,coverage_complete=True,
        activities_reviewed=list(ACTIVITIES),segments=segments)


def batch(item=None):
    return dict(protocol_version='four-person-v1',cohort='internal-roleplay',as_of=30,
                records=[record() if item is None else item])


def result(data):
    return prepare(ObservationBatch.model_validate(data))


def test_six_disjoint_activities_feed_kpi4_without_wait_and_no_quality_invention():
    r=result(batch())
    assert r['packet']['trials'][0]['activity_seconds']==[1]*6
    observation=r['observations'][0]
    assert observation['waiting_ms']==2000 and observation['inactive_ms']==1000
    assert observation['elapsed_ms']==9000 and observation['unobserved_ms']==0
    assert r['participant_count']==1 and r['observation_count']==1
    values={item['id']:item['value'] for item in r['report']['results']}
    assert values[4]==6 and values[5] is None
    assert r['packet']['trials'][0]['quality'] is None
    assert observation['server_observed_attention'] is False
    assert observation['assessment_reference_verified'] is False


@pytest.mark.parametrize('reason', ['coverage','gap','edge-gap','activities','stopped'])
def test_incomplete_or_stopped_records_remain_in_denominator_without_false_time(reason):
    item=record()
    if reason=='coverage':item['coverage_complete']=False
    if reason=='gap':item['segments'].pop(2)
    if reason=='edge-gap':item['segments'].pop()
    if reason=='activities':item['activities_reviewed'].pop()
    if reason=='stopped':item['trial']['outcome']='stopped'
    r=result(batch(item))
    assert len(r['packet']['trials'])==1
    assert r['packet']['trials'][0]['activity_seconds'] is None
    assert r['observations'][0]['unmeasured_reasons']
    assert next(x for x in r['report']['results'] if x['id']==4)['value'] is None


@pytest.mark.parametrize('kind', ['overlap','negative','zero','boolean','double-state','unknown-activity','overlong','future','prefilled','duplicate-activities'])
def test_invalid_intervals_or_totals_are_rejected(kind):
    item=record()
    if kind=='overlap':item['segments'][1]['started_at_ms']-=1
    if kind=='negative':item['segments'][0]['started_at_ms']=-1
    if kind=='zero':item['segments'][0]['ended_at_ms']=1000
    if kind=='boolean':item['segments'][0]['started_at_ms']=True
    if kind=='double-state':item['segments'][6]['activity']='source_search'
    if kind=='unknown-activity':item['segments'][0]['activity']='auto_click'
    if kind=='overlong':item['ended_at_ms']=86401001
    if kind=='future':item['ended_at_ms']=31000
    if kind=='prefilled':item['trial']['activity_seconds']=[0]*6
    if kind=='duplicate-activities':item['activities_reviewed'][1]=item['activities_reviewed'][0]
    with pytest.raises(ValidationError):result(batch(item))


def test_absent_activity_can_be_zero_only_when_all_six_were_checked():
    item=record()
    item['segments']=[dict(state='active',activity='review',started_at_ms=1000,ended_at_ms=10000)]
    assert result(batch(item))['packet']['trials'][0]['activity_seconds']==[0,0,0,0,9,0]


def test_participant_and_pair_boundaries_prevent_accidental_pooling():
    for mismatch in ['duplicate','overlap','pair-owner']:
        data=batch();other=copy.deepcopy(data['records'][0])
        if mismatch!='duplicate':other['trial'].update(trial_id='trial-2',method='manual')
        if mismatch=='pair-owner':other['participant_id']='P02'
        data['records'].append(other)
        with pytest.raises(ValidationError):result(data)


def test_different_participants_can_work_simultaneously():
    data=batch();other=copy.deepcopy(data['records'][0])
    other['participant_id']='P02';other['trial'].update(trial_id='trial-2',pair_id='pair-2')
    data['records'].append(other)
    assert result(data)['participant_count']==2


def test_four_people_eight_results_keep_paired_medians_and_quality_exclusion():
    data=batch();data['records']=[];data['as_of']=1000
    quality=dict(reference_version='internal-rubric-v1',reviewer='synthetic-reviewer',
        evidence_id='synthetic-quality',core_total=3,core_reflected=3,serious_total=1,
        serious_missed=0,measures_total=3,measures_unsuitable=0,serious_unsuitable=0,
        false_implemented=0,passed=True)
    for person in range(4):
        for order,method in enumerate(['manual','assisted'] if person%2==0 else ['assisted','manual']):
            item=record();item['participant_id']=f'P{person+1}'
            item['trial'].update(trial_id=f'trial-{person}-{method}',pair_id=f'pair-{person}',
                method=method,scenario_version='A-v1' if person<2 else 'B-v1',quality=copy.deepcopy(quality))
            start=order*400000;duration=(20+person*4)*1000//(1 if method=='manual' else 2)
            item.update(started_at_ms=start,ended_at_ms=start+duration*6,
                method_label='general-llm' if method=='manual' else 'safemate',
                segments=[dict(state='active',activity=name,started_at_ms=start+i*duration,
                    ended_at_ms=start+(i+1)*duration) for i,name in enumerate(ACTIVITIES)])
            data['records'].append(item)
    r=result(data);values={x['id']:x for x in r['report']['results']}
    assert r['participant_count']==4 and r['observation_count']==8
    assert values[5]['value']==50 and values[5]['measured_count']==4
    data['records'][0]['trial']['quality']['passed']=False
    values={x['id']:x for x in result(data)['report']['results']}
    assert values[5]['measured_count']==3 and values[5]['detail']['excluded_pairs']==1
    assert len(result(data)['packet']['trials'])==8


def test_cli_is_private_bounded_and_preserves_existing_output(tmp_path,capsys):
    source=tmp_path/'in.json';output=tmp_path/'out.json'
    source.write_text(json.dumps(batch()),encoding='utf-8-sig')
    assert convert(source,output)['observations']==1
    contents=output.read_bytes()
    assert len(json.loads(contents)['source_sha256'])==64
    with pytest.raises(FileExistsError):convert(source,output)
    assert output.read_bytes()==contents
    source.write_bytes(b'x'*(MAX_BYTES+1))
    assert main([str(source),'--output',str(tmp_path/'new.json')])==2
    assert 'private_details_redacted' in capsys.readouterr().out
    assert not (tmp_path/'new.json').exists()


def test_private_observations_cannot_be_written_under_git(tmp_path):
    source=tmp_path/'in.json';source.write_text(json.dumps(batch()),encoding='utf-8')
    repo=tmp_path/'repo';repo.mkdir();(repo/'.git').mkdir()
    with pytest.raises(ValueError):convert(source,repo/'private.json')
