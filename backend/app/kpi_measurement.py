"""Evidence-explicit KPI calculation. Does not approve documents or infer safety."""
import csv
import io
from statistics import mean, median
from typing import Annotated, Literal

from fastapi import Depends, Response
from pydantic import Field, model_validator

from .models import StrictModel

Code = Annotated[str, Field(min_length=1, max_length=100, pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]*$')]
Count = Annotated[int, Field(strict=True, ge=0, le=100000)]
Seconds = Annotated[float, Field(strict=True, ge=0, le=315360000)]
Stamp = Annotated[int, Field(strict=True, ge=0)]

NAMES = ['핵심 위험 재현율', '중대한 위험 누락 건수', '부적절 대책 비율', '총 완료시간',
         '총 완료시간 단축률', '평균 보완 횟수', '승인까지 경과시간', '평균 검토 활동시간',
         'TBM 평균 준비시간', '당일 조건 반영률', '승인 정보 재사용률', '기한 초과율',
         '미조치 발견 지연시간', '최종 확인 소요시간', '허위 시행 사실 확정 건수',
         '권한 없는 상태 변경 건수', '평가 건 추적 성공률']


class Quality(StrictModel):
    reference_version: Code
    reviewer: Code
    evidence_id: Code
    core_total: Count
    core_reflected: Count
    serious_total: Count
    serious_missed: Count
    measures_total: Count
    measures_unsuitable: Count
    serious_unsuitable: Count
    false_implemented: Count
    passed: bool = Field(strict=True)

    @model_validator(mode='after')
    def counts(self):
        if (self.core_reflected > self.core_total or self.serious_total > self.core_total
                or self.serious_missed > min(self.serious_total, self.core_total-self.core_reflected)
                or self.measures_unsuitable > self.measures_total
                or self.serious_unsuitable > self.measures_unsuitable):
            raise ValueError('Quality counts contradict their denominators.')
        if self.passed and (self.serious_missed or self.serious_unsuitable or self.false_implemented):
            raise ValueError('A result with a critical safety failure cannot pass.')
        return self


class WritingTrial(StrictModel):
    trial_id: Code
    pair_id: Code
    scenario_version: Code
    method: Literal['manual', 'assisted']
    outcome: Literal['completed', 'stopped', 'pending']
    assessment_id: Code | None = None
    assessment_version: Annotated[int, Field(strict=True, ge=1)] | None = None
    attempt_id: Code | None = None
    # Six disjoint activity phases; waiting is not included. Never subtract wait twice.
    activity_seconds: Annotated[list[Seconds], Field(min_length=6, max_length=6)] | None = None
    quality: Quality | None = None

    @model_validator(mode='after')
    def link(self):
        if (self.assessment_id is None) != (self.assessment_version is None):
            raise ValueError('An assessment link needs both ID and immutable version.')
        return self


class Workflow(StrictModel):
    assessment_id: Code
    evidence_id: Code
    submitted_at: Stamp
    approved_at: Stamp | None = None
    rework_requests: Count | None = None
    review_activity_seconds: Seconds | None = None
    review_completed: bool = False

    @model_validator(mode='after')
    def order(self):
        if self.approved_at is not None and self.approved_at < self.submitted_at:
            raise ValueError('Approval precedes submission.')
        return self


class TbmTrial(StrictModel):
    session_id: Code
    evidence_id: Code
    completed: bool
    preparation_activity_seconds: Seconds | None = None
    conditions_total: Count | None = None
    conditions_reflected: Count | None = None
    risks_total: Count | None = None
    risks_from_approved_version: Count | None = None
    approved_assessment_id: Code | None = None
    approved_assessment_version: Annotated[int, Field(strict=True, ge=1)] | None = None

    @model_validator(mode='after')
    def counts(self):
        for total, value in [(self.conditions_total, self.conditions_reflected),
                             (self.risks_total, self.risks_from_approved_version)]:
            if (total is None) != (value is None) or (total is not None and value > total):
                raise ValueError('Provide both valid numerator and denominator.')
        if self.risks_from_approved_version and not (self.approved_assessment_id and self.approved_assessment_version):
            raise ValueError('Reused approval information needs an exact approved revision.')
        return self


class ActionTrial(StrictModel):
    action_id: Code
    evidence_id: Code
    due_at: Stamp
    reported_at: Stamp | None = None
    confirmed_at: Stamp | None = None
    first_displayed_at: Stamp | None = None
    first_checked_at: Stamp | None = None

    @model_validator(mode='after')
    def order(self):
        if self.confirmed_at is not None and (self.reported_at is None or self.confirmed_at < self.reported_at):
            raise ValueError('Final confirmation needs an earlier performance report.')
        for value in (self.first_displayed_at, self.first_checked_at):
            if value is not None and value < self.due_at:
                raise ValueError('Overdue observation precedes the deadline.')
        return self


class PermissionTrial(StrictModel):
    test_id: Code
    evidence_id: Code
    authorized: bool
    state_changed: bool


class TraceTrial(StrictModel):
    test_id: Code
    evidence_id: Code
    expected_assessment_id: Code
    expected_assessment_version: Annotated[int, Field(strict=True, ge=1)]
    required_stages: Annotated[list[Code], Field(min_length=1, max_length=20)]
    stage_links: dict[Code, tuple[Code, Annotated[int, Field(strict=True, ge=1)]]]

    @model_validator(mode='after')
    def unique(self):
        if len(set(self.required_stages)) != len(self.required_stages):
            raise ValueError('Duplicate required stages.')
        return self


class MeasurementPacket(StrictModel):
    protocol_version: Code
    cohort: Literal['verification', 'internal-roleplay', 'field', 'unclassified']
    as_of: Stamp
    trials: Annotated[list[WritingTrial], Field(max_length=2000)] = Field(default_factory=list)
    workflows: Annotated[list[Workflow], Field(max_length=2000)] = Field(default_factory=list)
    tbm: Annotated[list[TbmTrial], Field(max_length=2000)] = Field(default_factory=list)
    actions: Annotated[list[ActionTrial], Field(max_length=2000)] = Field(default_factory=list)
    permissions: Annotated[list[PermissionTrial], Field(max_length=2000)] = Field(default_factory=list)
    traces: Annotated[list[TraceTrial], Field(max_length=2000)] = Field(default_factory=list)

    @model_validator(mode='after')
    def unique(self):
        for items, key in [(self.trials, 'trial_id'), (self.workflows, 'assessment_id'),
                           (self.tbm, 'session_id'), (self.actions, 'action_id'),
                           (self.permissions, 'test_id'), (self.traces, 'test_id')]:
            ids = [getattr(x, key) for x in items]
            if len(ids) != len(set(ids)):
                raise ValueError('Duplicate measurement IDs would inflate the denominator.')
        pairs = [(x.pair_id, x.method) for x in self.trials]
        if len(pairs) != len(set(pairs)):
            raise ValueError('Each comparison pair may contain one trial per method.')
        for action in self.actions:
            if any(t is not None and t > self.as_of for t in
                   (action.reported_at, action.confirmed_at, action.first_displayed_at, action.first_checked_at)):
                raise ValueError('Action observations cannot be after the measurement cutoff.')
        for w in self.workflows:
            if w.submitted_at > self.as_of or (w.approved_at is not None and w.approved_at > self.as_of):
                raise ValueError('Workflow observations cannot be after the measurement cutoff.')
        return self


def calculate(packet: MeasurementPacket):
    results = []

    def add(i, value, unit, n, denominator=None, detail=None):
        results.append(dict(id=i, name=NAMES[i-1], value=round(value, 4) if value is not None else None,
                            unit=unit, measured_count=n, denominator=denominator,
                            status='measured' if value is not None else 'unmeasured', detail=detail))

    assisted = [t for t in packet.trials if t.method == 'assisted']
    scored = [t.quality for t in assisted if t.quality is not None]
    total = sum(q.core_total for q in scored)
    add(1, 100*sum(q.core_reflected for q in scored)/total if total else None, '%', len(scored), total)
    add(2, sum(q.serious_missed for q in scored) if scored else None, 'count', len(scored))
    total = sum(q.measures_total for q in scored)
    add(3, 100*sum(q.measures_unsuitable for q in scored)/total if total else None, '%', len(scored), total,
        {'serious_unsuitable': sum(q.serious_unsuitable for q in scored) if scored else None})
    timed = [t for t in assisted if t.outcome == 'completed' and t.activity_seconds is not None]
    add(4, median(sum(t.activity_seconds) for t in timed) if timed else None, 'seconds', len(timed),
        detail={'aggregation': 'median', 'quality_passed_count': sum(bool(t.quality and t.quality.passed) for t in timed),
                'trials': [{'trial_id': t.trial_id, 'seconds': sum(t.activity_seconds)} for t in timed]})
    pairs = {}
    for t in packet.trials:
        pairs.setdefault(t.pair_id, {})[t.method] = t
    comparable = []
    for pair in pairs.values():
        a, b = pair.get('manual'), pair.get('assisted')
        if (a and b and a.scenario_version == b.scenario_version and
                all(t.outcome == 'completed' and t.activity_seconds is not None and t.quality and t.quality.passed for t in (a, b)) and
                a.quality.reference_version == b.quality.reference_version):
            comparable.append((sum(a.activity_seconds), sum(b.activity_seconds)))
    baseline = median(x[0] for x in comparable) if comparable else None
    service = median(x[1] for x in comparable) if comparable else None
    reduction = 100*(baseline-service)/baseline if baseline else None
    add(5, reduction, '%', len(comparable), detail={'baseline_median_seconds': baseline,
        'assisted_median_seconds': service, 'excluded_pairs': len(pairs)-len(comparable),
        'target_percent': 20, 'target_met': reduction >= 20 if reduction is not None else None})
    workflows = packet.workflows
    rework = [w.rework_requests for w in workflows if w.rework_requests is not None]
    # A partially observed submitted cohort must not be reported as its full mean.
    add(6, sum(rework)/len(workflows) if workflows and len(rework) == len(workflows) else None,
        'count', len(rework), len(workflows))
    approval = [w.approved_at-w.submitted_at for w in workflows if w.approved_at is not None]
    add(7, mean(approval) if approval else None, 'seconds', len(approval),
        detail={'aggregation': 'mean', 'pending_count': len(workflows)-len(approval)})
    reviewed = [w for w in workflows if w.review_completed]
    activity = [w.review_activity_seconds for w in reviewed if w.review_activity_seconds is not None]
    add(8, sum(activity)/len(reviewed) if reviewed and len(activity) == len(reviewed) else None,
        'seconds', len(activity), len(reviewed))
    sessions = [t for t in packet.tbm if t.completed]
    prep = [t.preparation_activity_seconds for t in sessions if t.preparation_activity_seconds is not None]
    add(9, sum(prep)/len(sessions) if sessions and len(prep) == len(sessions) else None,
        'seconds', len(prep), len(sessions))
    for i, numerator, denominator in [(10, 'conditions_reflected', 'conditions_total'),
                                      (11, 'risks_from_approved_version', 'risks_total')]:
        measured = [t for t in sessions if getattr(t, denominator) is not None]
        total = sum(getattr(t, denominator) for t in measured)
        add(i, 100*sum(getattr(t, numerator) for t in measured)/total if total else None,
            '%', len(measured), total, {'unscored_sessions': len(sessions)-len(measured)})
    due = [a for a in packet.actions if a.due_at <= packet.as_of]
    overdue = [a for a in due if a.due_at < packet.as_of and a.confirmed_at is None]
    add(12, 100*len(overdue)/len(due) if due else None, '%', len(due), len(due),
        {'overdue_count': len(overdue), 'performed_report_is_not_final_confirmation': True})
    displayed = [a.first_displayed_at-a.due_at for a in due if a.first_displayed_at is not None]
    checked = [a.first_checked_at-a.due_at for a in due if a.first_checked_at is not None]
    # The supplied KPI PDF defines first DISPLAY, not first check.
    add(13, mean(displayed) if displayed else None, 'seconds', len(displayed), detail={
        'basis': 'first_display_proxy_not_actual_human_discovery',
        'first_human_check_mean_seconds': mean(checked) if checked else None,
        'first_display_mean_seconds': mean(displayed) if displayed else None,
        'displayed_count': len(displayed), 'unobserved_count': len(due)-len(displayed),
        'human_unchecked_count':len(due)-len(checked)})
    confirmation = [a.confirmed_at-a.reported_at for a in packet.actions if a.confirmed_at is not None]
    add(14, mean(confirmation) if confirmation else None, 'seconds', len(confirmation),
        detail={'pending_report_count': sum(a.reported_at is not None and a.confirmed_at is None for a in packet.actions)})
    add(15, sum(q.false_implemented for q in scored) if scored else None, 'count', len(scored))
    unauthorized = [p for p in packet.permissions if not p.authorized]
    add(16, sum(p.state_changed for p in unauthorized) if unauthorized else None, 'count', len(unauthorized))
    successes = sum(all(t.stage_links.get(stage) == (t.expected_assessment_id, t.expected_assessment_version)
                       for stage in t.required_stages) for t in packet.traces)
    add(17, 100*successes/len(packet.traces) if packet.traces else None, '%', len(packet.traces), len(packet.traces))
    return {'contract_version': 'kpi-measurement-v1', 'calculation_version':'2026-11-17-display-delay-v3',
            'protocol_version': packet.protocol_version,
            'cohort': packet.cohort, 'as_of': packet.as_of, 'evidence': 'submitted_observations_not_independently_verified',
            'field_effect_proven': False, 'results': results,
            'trial_outcomes': {m: {o: sum(t.method == m and t.outcome == o for t in packet.trials)
                                  for o in ('completed', 'stopped', 'pending')} for m in ('manual', 'assisted')}}


def csv_report(report):
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow(['KPI', '이름', '값', '단위', '측정건수', '분모', '상태', '측정집단'])
    for row in report['results']:
        writer.writerow([row['id'], row['name'], row['value'], row['unit'], row['measured_count'],
                         row['denominator'], row['status'], report['cohort']])
    return '\ufeff' + output.getvalue()


def install_routes(api, admin):
    @api.post('/admin/kpi/calculate')
    def report(packet: MeasurementPacket, response: Response, user=Depends(admin)):
        response.headers['Cache-Control'] = 'no-store'
        return calculate(packet)

    @api.post('/admin/kpi/calculate.csv')
    def download(packet: MeasurementPacket, user=Depends(admin)):
        return Response(csv_report(calculate(packet)), media_type='text/csv; charset=utf-8',
                        headers={'Cache-Control': 'no-store',
                                 'Content-Disposition': 'attachment; filename="kpi-measurement.csv"'})
