"""Bounded assessment-list filters; dates mean assessment_date, not deadlines."""
import re
from datetime import date
from sqlalchemy import select, and_, or_, exists
from . import tables as t
from .errors import DomainError
from .repository import count


def _date(value):
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise DomainError('INVALID_DATE_FILTER', '기간은 YYYY-MM-DD 형식으로 입력하세요.', 422)
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise DomainError('INVALID_DATE_FILTER', '실제로 존재하는 날짜를 입력하세요.', 422) from exc


def list_assessments(repo, *, limit=20, offset=0, site_id=None, q=None,
                     date_from=None, date_to=None, document_state=None):
    """Keep the old total/items response and deterministic pagination ordering."""
    if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or offset < 0:
        raise DomainError('INVALID_PAGINATION', '조회 범위를 확인하세요.', 422)
    if document_state not in (None, 'draft', 'saved'):
        raise DomainError('INVALID_DOCUMENT_STATE', '작성중(draft) 또는 저장본(saved)만 조회할 수 있습니다.', 422)
    start, end = _date(date_from), _date(date_to)
    if start is not None and end is not None and start > end:
        raise DomainError('INVALID_DATE_RANGE', '시작일은 종료일보다 늦을 수 없습니다.', 422)
    if q is not None:
        if not isinstance(q, str) or len(q) > 300 or '\x00' in q:
            raise DomainError('INVALID_QUERY', '검색어는 300자 이내로 입력하세요.', 422)
        try:
            q.encode('utf-8')
        except UnicodeError as exc:
            raise DomainError('INVALID_QUERY', '검색어의 문자 형식을 확인하세요.', 422) from exc
        q = q.strip()
    conditions = []
    a = t.assessments.c
    if site_id is not None:
        conditions.append(a.site_id == site_id)
    if document_state is not None:
        conditions.append(a.document_state == document_state)
    if start is not None:
        conditions.append(a.assessment_date >= start)
    if end is not None:
        conditions.append(a.assessment_date <= end)
    if q:
        # Escape LIKE wildcards as literal user text; never interpolate SQL.
        task_match = exists(select(1).where(
            t.assessment_tasks.c.assessment_id == a.assessment_id,
            t.assessment_tasks.c.name.contains(q, autoescape=True)))
        site_match = exists(select(1).where(
            t.sites.c.site_id == a.site_id, t.sites.c.name.contains(q, autoescape=True)))
        conditions.append(or_(a.title.contains(q, autoescape=True),
                              a.author_name.contains(q, autoescape=True), task_match, site_match))
    where = and_(*conditions) if conditions else None
    query = select(t.assessments)
    if where is not None:
        query = query.where(where)
    with repo.db.session() as connection:
        total = count(connection, t.assessments, where)
        rows = connection.execute(query.order_by(a.updated_at.desc(), a.assessment_id)
                                  .limit(limit).offset(offset))
        return {'total': total, 'items': [dict(row) for row in rows]}
