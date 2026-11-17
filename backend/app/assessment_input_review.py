"""Administrator review of explicit immutable revisions. No inferred risk priority."""
import csv
import io
from collections import Counter
from typing import Annotated

from fastapi import Depends, Response
from pydantic import Field, model_validator
from sqlalchemy import select

from . import tables
from .assessment_checks import check_assessment, POLICY_VERSION
from .assessment_csv import safe_cell
from .errors import DomainError
from .models import StrictModel


class Revision(StrictModel):
    assessment_id: Annotated[str, Field(min_length=1,max_length=120,pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]*$')]
    version: Annotated[int, Field(strict=True,ge=1)]


class ReviewRequest(StrictModel):
    revisions: Annotated[list[Revision], Field(min_length=1,max_length=50)]

    @model_validator(mode='after')
    def distinct(self):
        ids=[(r.assessment_id,r.version) for r in self.revisions]
        if len(ids)!=len(set(ids)):
            raise ValueError('Select each immutable revision once.')
        return self


def review(repo, request):
    # One read transaction; do not mix a changing latest document with selected revisions.
    import json
    from sqlalchemy import tuple_
    keys=[(r.assessment_id,r.version) for r in request.revisions]
    t=tables.assessment_revisions
    with repo.db.session() as c:
        rows=c.execute(select(t.c.assessment_id,t.c.version,t.c.snapshot_json).where(
            tuple_(t.c.assessment_id,t.c.version).in_(keys))).fetchall()
    snapshots={(r['assessment_id'],r['version']):r['snapshot_json'] for r in rows}
    if len(snapshots)!=len(keys):
        raise DomainError('ASSESSMENT_REVISION_NOT_FOUND','선택한 평가표 버전 중 존재하지 않는 항목이 있습니다. 일부만 성공 처리하지 않습니다.',404)
    if sum(len(v.encode('utf-8')) for v in snapshots.values())>8*1024*1024:
        raise DomainError('INPUT_REVIEW_TOO_LARGE','검토할 원문의 합계가 큽니다. 선택한 평가표를 나눠 조회하세요.',422)
    items=[]
    risk_count=0
    for aid,version in keys:
        try:
            doc=json.loads(snapshots[aid,version])
        except (ValueError,TypeError):
            raise DomainError('ASSESSMENT_REVISION_INVALID','저장된 평가표 버전의 형식을 확인하세요.',503) from None
        if not isinstance(doc,dict):
            raise DomainError('ASSESSMENT_REVISION_INVALID','저장된 평가표 버전의 형식을 확인하세요.',503)
        if (doc.get('assessment_id'),doc.get('version'))!=(aid,version):
            raise DomainError('ASSESSMENT_REVISION_INVALID','저장된 평가표 버전의 식별자를 확인하세요.',503)
        risk_count+=sum(len(task.get('risk_items',[])) for task in doc.get('tasks',[]))
        if risk_count>3000:
            raise DomainError('INPUT_REVIEW_TOO_LARGE','한 번에 최대 3,000개 위험 항목을 검토합니다. 평가표를 나눠 조회하세요.',422)
        items.append(check_assessment(doc))
    counts=Counter(w['code'] for item in items for w in item['warnings'])
    return {'contract_version':'assessment-input-review-v1','policy_version':POLICY_VERSION,
            'selected_revision_count':len(items),'revisions_needing_review':sum(bool(i['warning_count']) for i in items),
            'warning_count':sum(i['warning_count'] for i in items),'warning_counts':dict(sorted(counts.items())),
            'items':items,'order_basis':'requested_revision_order','source_modified':False,
            'approval_assessed':False,'safety_assessed':False,'actual_measures_verified':False,
            'notice':'문서 입력 상태 검토입니다. 공란·미기재·미평가를 구분하며 실제 위험도·이행·승인·법정 적합성을 판정하지 않습니다.'}


def csv_report(report):
    output=io.StringIO(newline='');writer=csv.writer(output)
    writer.writerow(['assessment_id','version','document_state','input_review_status','warning_code',
                     'field','task_index','risk_index','message','policy_version'])
    for item in report['items']:
        for warning in item['warnings'] or [{}]:
            row=[item['assessment_id'],item['version'],item['document_state'],item['status'],
                 *[warning.get(k) for k in ('code','field','task_index','risk_index','message')],report['policy_version']]
            writer.writerow([safe_cell(v) for v in row])
    return '\ufeff'+output.getvalue()


def install_routes(api,repo,admin):
    @api.post('/admin/assessments/input-review')
    def check(data:ReviewRequest,response:Response,user=Depends(admin)):
        response.headers['Cache-Control']='no-store'
        return review(repo,data)

    @api.post('/admin/assessments/input-review.csv')
    def export(data:ReviewRequest,user=Depends(admin)):
        return Response(csv_report(review(repo,data)),media_type='text/csv; charset=utf-8',headers={
            'Cache-Control':'no-store','Content-Disposition':'attachment; filename="assessment-input-review.csv"'})
