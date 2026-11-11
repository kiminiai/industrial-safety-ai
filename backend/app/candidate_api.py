"""Read-only, versioned candidate window for issue #6; no ranking/label changes.

This is document retrieval, NOT the analyst's unreleased final checklist model.
The existing search service is injected so its ranking and provenance stay intact.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from typing import Annotated, Callable

from fastapi import Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .errors import DomainError

CONTRACT_VERSION = 'candidate-window-v1'
SHA256 = re.compile(r'^[0-9a-f]{64}$')
UID = re.compile(r'^[0-9a-f]{64}:DOC-[0-9]{5,}$')
SEARCH_IDENTITY_FIELDS = ('engine', 'mode', 'corpus_sha256', 'source_sha256',
                          'analysis_commit', 'retrieval_blob')


def digest(value: object) -> str:
    """Hash canonical JSON, rejecting non-finite numbers and invalid Unicode."""
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True,
                         separators=(',', ':'), allow_nan=False).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


class CandidateRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    query: str = Field(min_length=1, max_length=10000)
    scenario_id: str | None = Field(default=None, pattern=r'^[A-Za-z0-9_-]{1,80}$')
    limit: Annotated[int, Field(strict=True, ge=1, le=20)] = 5
    candidate_limit: Annotated[int, Field(strict=True, ge=1, le=20)] = 20
    exclude_document_uids: list[str] = Field(default_factory=list, max_length=100)
    expected_search_fingerprint: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')

    @field_validator('query')
    @classmethod
    def query_text(cls, value: str) -> str:
        if not value.strip() or '\x00' in value:
            raise ValueError('A nonblank query is required.')
        value.encode('utf-8')
        return value  # Do not rewrite the analyst's scenario or infer conditions.

    @field_validator('exclude_document_uids')
    @classmethod
    def valid_uids(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values) or any(not UID.fullmatch(x) for x in values):
            raise ValueError('Unique versioned document UIDs are required.')
        return values

    @model_validator(mode='after')
    def window_rules(self) -> 'CandidateRequest':
        if self.limit > self.candidate_limit:
            raise ValueError('limit cannot exceed candidate_limit.')
        if self.exclude_document_uids and self.expected_search_fingerprint is None:
            raise ValueError('Subsequent windows require the previous search fingerprint.')
        return self


def _invalid() -> DomainError:
    return DomainError('INVALID_CANDIDATE_OUTPUT', '검색 문서와 원본 근거 연결을 확인하세요.', 502)


def candidate_window(request: CandidateRequest, retrieve: Callable[[str, int], dict]) -> dict:
    """Preserve retrieval order and all evidence; omit ONLY user-excluded documents.

    The bounded window is not an exhaustive corpus search. No exact/semantic risk
    grouping, condition reranking, zero-score replacement or model selection here.
    """
    try:
        result = retrieve(request.query, request.candidate_limit)
    except DomainError:
        raise
    except Exception as exc:
        raise DomainError('SEARCH_FAILED', '검색 처리에 실패했습니다.', 502) from exc
    if not isinstance(result, dict) or not isinstance(result.get('search'), dict):
        raise DomainError('SEARCH_HANDOFF_REQUIRED', '버전과 원본 연결을 제공하는 검색 모듈이 필요합니다.', 503)
    try:
        search = result['search']
        identity = {key: search[key] for key in SEARCH_IDENTITY_FIELDS}
        if search.get('engine')=='e5':
            identity.update({key:search[key] for key in ('model_revision','model_manifest_sha256',
                'embedding_sha256','postprocessing_blob')})
        if (any(not isinstance(x, str) or not x for x in identity.values())
                or not SHA256.fullmatch(identity['corpus_sha256'])
                or not SHA256.fullmatch(identity['source_sha256'])
                or type(search['document_count']) is not int or search['document_count'] < 0):
            raise _invalid()
        fingerprint = digest(identity)
        if request.expected_search_fingerprint and request.expected_search_fingerprint != fingerprint:
            raise DomainError('SEARCH_VERSION_CONFLICT', '검색 버전이 바뀌었습니다. 첫 검색부터 다시 진행하세요.', 409)
        if any(not uid.startswith(identity['corpus_sha256'] + ':') for uid in request.exclude_document_uids):
            raise DomainError('SEARCH_VERSION_CONFLICT', '제외한 문서가 다른 검색 자료 버전에 속합니다.', 409)
        hits = result['items']
        if not isinstance(hits, list) or len(hits) > request.candidate_limit:
            raise _invalid()
        if search['document_count'] < len(hits):
            raise _invalid()
        excluded = set(request.exclude_document_uids)
        seen_uids, source_records, available = set(), {}, []
        excluded_count = 0
        for index, hit in enumerate(hits, 1):
            uid = hit['document_uid']
            refs = hit['source_records']
            if (not isinstance(uid, str) or not UID.fullmatch(uid) or uid in seen_uids
                    or uid != identity['corpus_sha256'] + ':' + hit['document_id']
                    or type(hit['rank']) is not int or hit['rank'] != index
                    or not isinstance(refs, list) or not refs
                    or type(hit['source_count']) is not int or hit['source_count'] != len(refs)
                    or hit['source_ids'] != [ref['source_id'] for ref in refs]
                    or hit['citation_chunk_id'] != refs[0]['chunk_id']
                    or hit['evidence']['chunk_id'] != hit['citation_chunk_id']
                    or hit['catalog_id'] != refs[0]['catalog_id']
                    or not isinstance(hit['metadata']['risk_factor'], str)
                    or not hit['metadata']['risk_factor'].strip()):
                raise _invalid()
            seen_uids.add(uid)
            local_refs = set()
            for ref in refs:
                if (not all(isinstance(ref[k], str) and ref[k] for k in ('record_id', 'chunk_id', 'catalog_id'))
                        or type(ref['source_row']) is not int or ref['source_row'] < 1
                        or (ref['source_id'] is not None and not isinstance(ref['source_id'], str))
                        or ref['record_id'] in local_refs):
                    raise _invalid()
                local_refs.add(ref['record_id'])
                if ref['record_id'] in source_records and source_records[ref['record_id']] != ref:
                    raise _invalid()
                source_records[ref['record_id']] = ref
            # Source existence is NOT a relevance judgement or current-site fact.
            item = copy.deepcopy(hit)
            item.update(original_rank=index, relevance=None,
                        condition_alignment='unreviewed', evidence_relation='unreviewed',
                        current_measures_verified=False)
            if uid in excluded:
                excluded_count += 1
            else:
                available.append(item)
        selected = available[:request.limit]
        for index, item in enumerate(selected, 1):
            item['rank'] = index
        shown_refs = {ref['record_id'] for item in selected for ref in item['source_records']}
        body = {
            'contract_version': CONTRACT_VERSION,
            'result_stage': 'document_retrieval',
            'request': request.model_dump(),
            'query_sha256': hashlib.sha256(request.query.encode('utf-8')).hexdigest(),
            'search_identity': identity, 'search_fingerprint': fingerprint,
            'items': selected,
            'state': 'results' if selected else ('excluded_window' if hits else 'no_results'),
            'counts': {
                'corpus_document_count': search['document_count'],
                'retrieved_document_count': len(hits),
                'retrieved_unique_source_record_count': len(source_records),
                'excluded_document_count': excluded_count,
                'returned_document_count': len(selected),
                'returned_unique_source_record_count': len(shown_refs),
                'unfilled_slots': request.limit - len(selected),
                'remaining_in_window': max(0, len(available) - len(selected)),
                'has_more_in_window': len(available) > len(selected),
                'window_may_be_truncated': len(hits) == request.candidate_limit,
                'total_relevant_matches': None,
            },
            'quality_validated': False, 'semantic_dedup_applied': False,
            'condition_reranking_applied': False, 'labels_applied': False,
            'notice': ('검색 문서 후보입니다. 최종 체크리스트 추천 모델 결과가 아니며, '
                       '출처가 있다는 사실은 직접 관련성이나 현재 현장 조치를 확인한 것이 아닙니다. '
                       '건수는 조회한 후보 범위이며 전체 적합 결과 수가 아닙니다.'),
        }
        body['snapshot_id'] = digest(body)
        return body
    except DomainError:
        raise
    except (KeyError, TypeError, ValueError, UnicodeError, OverflowError) as exc:
        raise _invalid() from exc


def install_candidate_routes(api, retrieve: Callable[[str, int], dict]) -> None:
    @api.post('/search/candidates')
    def candidates(data: CandidateRequest, response: Response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return candidate_window(data, retrieve)
