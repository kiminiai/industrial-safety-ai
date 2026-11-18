"""Read-only, version-bounded UX comparison. Not a KPI4/5 quality experiment."""
import csv
import io
from typing import Annotated

from fastapi import Depends, Response
from pydantic import Field, model_validator
from sqlalchemy import select

from .access_store import events
from .errors import DomainError
from .kpi_funnel import summarize_funnel
from .models import StrictModel
from .step_events import Code


class Window(StrictModel):
    from_ts: Annotated[int, Field(strict=True, ge=0)]
    to_ts: Annotated[int, Field(strict=True, ge=1)]
    flow_version: Code
    ui_version: Code

    @model_validator(mode='after')
    def interval(self):
        if not 0 < self.to_ts-self.from_ts <= 31*86400:
            raise ValueError('Each window must be positive and at most 31 days.')
        if not self.flow_version.startswith(('assessment-v3-', 'tbm-v4-', 'tbm-reference-v1-')):
            raise ValueError('Use a supported assessment or TBM step contract.')
        return self


class Comparison(StrictModel):
    protocol_version: Code
    before: Window
    after: Window

    @model_validator(mode='after')
    def comparable(self):
        if self.before.flow_version != self.after.flow_version:
            raise ValueError('Do not mix flow versions or verification/field groups.')
        if self.before.ui_version == self.after.ui_version and self.before.to_ts > self.after.from_ts:
            raise ValueError('Same-UI time comparisons require ordered non-overlapping windows.')
        return self


def fetch_rows(store, window):
    with store.engine.connect() as c:
        rows=c.execute(select(events).where(events.c.received_at>=window.from_ts,
            events.c.received_at<window.to_ts,events.c.flow_version==window.flow_version,
            events.c.ui_version==window.ui_version).order_by(events.c.sequence).limit(50001)).mappings().all()
    if len(rows)>50000:
        raise DomainError('KPI_RANGE_TOO_LARGE','데이터를 자르지 않습니다. 비교 조회 기간을 줄여 주세요.',422)
    return rows


def compare(data, before_rows, after_rows):
    # One attempt crossing observation windows cannot become two independent participants.
    left={(r['user_id'],r['attempt_id']) for r in before_rows}
    right={(r['user_id'],r['attempt_id']) for r in after_rows}
    if left & right:
        raise DomainError('KPI_ATTEMPT_OVERLAP','동일 작성 시도가 양쪽에 있습니다. 독립 비교 집단을 지정하세요.',409)
    def summary(rows):
        cohorts=summarize_funnel(rows)['cohorts']
        if not cohorts:return None
        if len(cohorts)!=1 or not cohorts[0].get('supported'):
            raise DomainError('KPI_COHORT_CONFLICT','흐름·화면 버전의 단계 계약이 일치하지 않습니다.',409)
        return cohorts[0]
    before,after=summary(before_rows),summary(after_rows)
    def delta(a,b):return round(b-a,4) if a is not None and b is not None else None
    changes=[]
    if before and after:
        by_step={s['step_id']:s for s in after['steps']}
        for a in before['steps']:
            b=by_step[a['step_id']]
            changes.append({'step_id':a['step_id'],
                'before_reached':a['reached_attempts'],'after_reached':b['reached_attempts'],
                'conversion_delta_percentage_points':delta(a['conversion_percent'],b['conversion_percent']),
                'median_activity_delta_ms':delta(a['median_reported_nonwaiting_active_ms'],
                                                 b['median_reported_nonwaiting_active_ms'])})
    return {'contract_version':'kpi-funnel-comparison-v1','protocol_version':data.protocol_version,
        'counting_version':'ordered-step-entry-v2',
        'before_window':data.before.model_dump(),'after_window':data.after.model_dump(),
        'before':before,'after':after,'steps':changes,
        'completion_delta_percentage_points':delta(before['completion_percent'],after['completion_percent'])
            if before and after else None,
        'status':'observed_cohorts_compared' if before and after and
            before['observed_started_attempts'] and after['observed_started_attempts'] else 'insufficient_observations',
        'time_basis':'server_receipt_utc','activity_basis':'client_reported_visible_focused_nonwaiting',
        'automatic_dropout_inference':False,'complete_history_verified':False,
        'quality_passed':None,'field_effect_proven':False,'kpi4_or_5_verified':False,
        'notice':'관측된 UI 단계 비교입니다. 동일 시나리오·품질 통과·실사용자 시험은 별도 확인하며 미진행을 이탈로 확정하지 않습니다.'}


def csv_report(report):
    output=io.StringIO(newline='');fields=['step_id','before_reached','after_reached',
        'conversion_delta_percentage_points','median_activity_delta_ms','comparison_status',
        'protocol_version','flow_version','before_ui_version','after_ui_version',
        'before_from_ts','before_to_ts','after_from_ts','after_to_ts','counting_version',
        'before_reported_completions_without_ordered_path','after_reported_completions_without_ordered_path']
    before,after=report['before_window'],report['after_window']
    context={'comparison_status':report['status'],'protocol_version':report['protocol_version'],
        'flow_version':before['flow_version'],'before_ui_version':before['ui_version'],
        'after_ui_version':after['ui_version'],'before_from_ts':before['from_ts'],
        'before_to_ts':before['to_ts'],'after_from_ts':after['from_ts'],'after_to_ts':after['to_ts'],
        'counting_version':report['counting_version'],
        'before_reported_completions_without_ordered_path':report['before']['reported_completions_without_ordered_path'] if report['before'] else None,
        'after_reported_completions_without_ordered_path':report['after']['reported_completions_without_ordered_path'] if report['after'] else None}
    writer=csv.DictWriter(output,fieldnames=fields);writer.writeheader()
    writer.writerows([{**row,**context} for row in report['steps']] or [context])
    return '\ufeff'+output.getvalue()


def install_routes(api, available, admin):
    @api.post('/admin/kpi/funnel/compare')
    def comparison(data:Comparison,response:Response,user=Depends(admin)):
        store=available();response.headers['Cache-Control']='no-store'
        return compare(data,fetch_rows(store,data.before),fetch_rows(store,data.after))

    @api.post('/admin/kpi/funnel/compare.csv')
    def export(data:Comparison,user=Depends(admin)):
        store=available();report=compare(data,fetch_rows(store,data.before),fetch_rows(store,data.after))
        return Response(csv_report(report),media_type='text/csv; charset=utf-8',headers={
            'Cache-Control':'no-store','Content-Disposition':'attachment; filename="funnel-comparison.csv"'})
