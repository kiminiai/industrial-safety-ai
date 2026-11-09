"""Private checklist-evaluation handoff for issue #6, never training/serving data.

Keep relevance, representative-risk matches, conditions and semantic groups
separate. Validate references and versions; do not manufacture or change labels.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .candidate_api import CONTRACT_VERSION, digest
from .errors import DomainError

Identifier = Annotated[str, Field(pattern=r'^[A-Za-z0-9_.:-]{1,180}$')]
Hash = Annotated[str, Field(pattern=r'^[0-9a-f]{64}$')]
Text = Annotated[str, Field(min_length=1, max_length=10000, pattern=r'\S')]
SmallText = Annotated[str, Field(min_length=1, max_length=1000, pattern=r'\S')]
ModelName = Annotated[str, Field(pattern=r'^[A-Za-z0-9_./:-]{1,180}$')]
MAX_FILE_BYTES = 8 * 1024 * 1024


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)


class Evidence(StrictModel):
    document_id: Annotated[str, Field(pattern=r'^DOC-[0-9]{5,}$')]
    source_ids: list[str | None] = Field(min_length=1, max_length=5000)
    relation: Literal['direct', 'indirect', 'mismatch', 'unreviewed'] = 'unreviewed'


class ReferenceRisk(StrictModel):
    hazard_id: Identifier
    description: Text
    occurrence_conditions: list[SmallText] = Field(default_factory=list, max_length=30)
    unconfirmed_conditions: list[SmallText] = Field(default_factory=list, max_length=30)
    evidence_candidates: list[Evidence] = Field(default_factory=list, max_length=100)


class Scenario(StrictModel):
    scenario_id: Identifier
    query: Text
    reference_risks: list[ReferenceRisk] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def ids_unique(self):
        _unique([x.hazard_id for x in self.reference_risks], 'DUPLICATE_REFERENCE_RISK')
        if not self.query.strip() or '\x00' in self.query:
            raise ValueError('INVALID_QUERY')
        self.query.encode('utf-8')
        return self


class ChecklistDataset(StrictModel):
    schema_version: Literal['checklist-evaluation-v1'] = 'checklist-evaluation-v1'
    dataset_id: Identifier
    dataset_version: Identifier
    corpus_sha256: Hash
    status: Literal['draft', 'frozen'] = 'draft'
    review_status: Literal['candidate', 'team_reviewed', 'expert_reviewed'] = 'candidate'
    scenarios: list[Scenario] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def valid_state(self):
        _unique([x.scenario_id for x in self.scenarios], 'DUPLICATE_SCENARIO')
        if self.status == 'frozen' and self.review_status == 'candidate':
            raise ValueError('FROZEN_DATASET_REQUIRES_DECLARED_REVIEW')
        return self


class RunItem(StrictModel):
    result_id: Identifier
    rank: Annotated[int, Field(strict=True, ge=1, le=20)]
    risk_text: Text
    evidence: list[Evidence] = Field(min_length=1, max_length=100)


class ChecklistRun(StrictModel):
    schema_version: Literal['checklist-run-v1'] = 'checklist-run-v1'
    run_id: Identifier
    dataset_version: Identifier
    corpus_sha256: Hash
    scenario_id: Identifier
    query_sha256: Hash
    result_stage: Literal['document_retrieval', 'final_checklist']
    model_name: ModelName
    model_revision: ModelName
    postprocessing_version: Identifier
    top_k: Annotated[int, Field(strict=True, ge=1, le=20)] = 5
    items: list[RunItem] = Field(default_factory=list, max_length=20)

    @model_validator(mode='after')
    def valid_order(self):
        if len(self.items) > self.top_k or [x.rank for x in self.items] != list(range(1, len(self.items) + 1)):
            raise ValueError('RUN_SLOT_ORDER_INVALID')
        _unique([x.result_id for x in self.items], 'DUPLICATE_RESULT')
        return self


class Judgment(StrictModel):
    result_id: Identifier
    label_status: Literal['judged', 'pending', 'unjudged'] = 'unjudged'
    relevance: Annotated[int, Field(strict=True, ge=0, le=2)] | None = None
    representative_match_status: Literal['judged', 'pending', 'unjudged'] = 'unjudged'
    matched_hazard_ids: list[Identifier] = Field(default_factory=list, max_length=100)
    condition_alignment: Literal['match', 'partial', 'mismatch', 'unknown'] = 'unknown'
    evidence_relation: Literal['direct', 'indirect', 'mismatch', 'unreviewed'] = 'unreviewed'
    semantic_group_id: Identifier | None = None
    notes: str | None = Field(default=None, max_length=4000)

    @model_validator(mode='after')
    def explicit_labels(self):
        if (self.label_status == 'judged') != (self.relevance is not None):
            raise ValueError('RELEVANCE_STATUS_MISMATCH')
        if self.representative_match_status != 'judged' and self.matched_hazard_ids:
            raise ValueError('UNREVIEWED_MATCHES_NOT_ALLOWED')
        _unique(self.matched_hazard_ids, 'DUPLICATE_MATCH')
        return self


class JudgmentSet(StrictModel):
    run_id: Identifier
    dataset_version: Identifier
    corpus_sha256: Hash
    judgments: list[Judgment] = Field(default_factory=list, max_length=20)


def _unique(items: list, message: str) -> None:
    if len(set(items)) != len(items):
        raise ValueError(message)


def _pairs(items: list[tuple]) -> dict:
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('DUPLICATE_JSON_KEY')
        result[key] = value
    return result


def _constant(_value: str):
    raise ValueError('NONFINITE_JSON')


def load_private_json(path: Path) -> tuple[dict, str]:
    """Read one bounded snapshot; never echo paths, source text or raw errors."""
    if path.is_symlink():
        raise ValueError('SYMLINK_INPUT')
    with path.open('rb') as stream:
        raw = stream.read(MAX_FILE_BYTES + 1)
    if not raw or len(raw) > MAX_FILE_BYTES:
        raise ValueError('INPUT_SIZE')
    value = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_pairs, parse_constant=_constant)
    if not isinstance(value, dict):
        raise ValueError('OBJECT_REQUIRED')
    # Reject escaped lone surrogates too, not just a malformed byte encoding.
    digest(value)
    return value, hashlib.sha256(raw).hexdigest()


def run_from_candidate_snapshot(snapshot: dict, dataset_version: str) -> ChecklistRun:
    """Transport a backend window without disguising it as a final checklist."""
    body = dict(snapshot)
    supplied_hash = body.pop('snapshot_id', None)
    if supplied_hash != digest(body) or body.get('contract_version') != CONTRACT_VERSION:
        raise ValueError('CANDIDATE_SNAPSHOT_MISMATCH')
    req = body['request']
    if req['exclude_document_uids']:
        raise ValueError('FIRST_WINDOW_REQUIRED_FOR_EVALUATION')
    if body['result_stage'] != 'document_retrieval':
        raise ValueError('RESULT_STAGE_MISMATCH')
    identity = body['search_identity']
    if body['search_fingerprint'] != digest(identity):
        raise ValueError('SEARCH_FINGERPRINT_MISMATCH')
    if body['query_sha256'] != hashlib.sha256(req['query'].encode('utf-8')).hexdigest():
        raise ValueError('QUERY_HASH_MISMATCH')
    if not req['scenario_id']:
        raise ValueError('SCENARIO_REQUIRED')
    items = []
    for item in body['items']:
        if item['document_uid'] != identity['corpus_sha256'] + ':' + item['document_id']:
            raise ValueError('DOCUMENT_VERSION_MISMATCH')
        items.append(RunItem(result_id=item['document_id'], rank=item['rank'],
                             risk_text=item['metadata']['risk_factor'],
                             evidence=[Evidence(document_id=item['document_id'], source_ids=item['source_ids'])]))
    return ChecklistRun(run_id=supplied_hash, dataset_version=dataset_version,
        corpus_sha256=identity['corpus_sha256'], scenario_id=req['scenario_id'],
        query_sha256=body['query_sha256'], result_stage='document_retrieval',
        model_name=identity['engine'] + '-' + identity['mode'], model_revision=identity['retrieval_blob'],
        postprocessing_version='none-document-window-v1', top_k=req['limit'], items=items)


def inspect_checklist_handoff(dataset: ChecklistDataset, run: ChecklistRun,
                              judgments: JudgmentSet, documents: list[dict], corpus_sha256: str) -> dict:
    """Validate alignment. No metric value, gold label or scientific claim generated."""
    if not (dataset.corpus_sha256 == run.corpus_sha256 == judgments.corpus_sha256 == corpus_sha256):
        raise ValueError('CORPUS_VERSION_MISMATCH')
    if dataset.dataset_version != run.dataset_version or run.dataset_version != judgments.dataset_version:
        raise ValueError('DATASET_VERSION_MISMATCH')
    if run.run_id != judgments.run_id:
        raise ValueError('RUN_ID_MISMATCH')
    lookup = {}
    for document in documents:
        did = document['document_id']
        if did in lookup:
            raise ValueError('DUPLICATE_CORPUS_DOCUMENT')
        if (document['source_ids'] != [r['source_id'] for r in document['source_records']]
                or document['source_count'] != len(document['source_records'])):
            raise ValueError('CORPUS_REFERENCE_MISMATCH')
        lookup[did] = document

    def verify(evidence: Evidence) -> None:
        if evidence.document_id not in lookup:
            raise ValueError('UNKNOWN_DOCUMENT')
        if evidence.source_ids != lookup[evidence.document_id]['source_ids']:
            raise ValueError('SOURCE_ID_MISMATCH')

    scenarios = {x.scenario_id: x for x in dataset.scenarios}
    if run.scenario_id not in scenarios:
        raise ValueError('UNKNOWN_SCENARIO')
    scenario = scenarios[run.scenario_id]
    if run.query_sha256 != hashlib.sha256(scenario.query.encode('utf-8')).hexdigest():
        raise ValueError('QUERY_VERSION_MISMATCH')
    for item in dataset.scenarios:
        for hazard in item.reference_risks:
            for evidence in hazard.evidence_candidates:
                verify(evidence)
    results = {x.result_id: x for x in run.items}
    for item in run.items:
        for evidence in item.evidence:
            verify(evidence)
        if run.result_stage == 'document_retrieval':
            if len(item.evidence) != 1 or item.result_id != item.evidence[0].document_id:
                raise ValueError('DOCUMENT_RESULT_ID_MISMATCH')
            if item.risk_text != lookup[item.result_id]['metadata']['risk_factor']:
                raise ValueError('DOCUMENT_TEXT_MISMATCH')
    _unique([x.result_id for x in judgments.judgments], 'DUPLICATE_JUDGMENT')
    hazards = {x.hazard_id for x in scenario.reference_risks}
    for item in judgments.judgments:
        if item.result_id not in results or not set(item.matched_hazard_ids) <= hazards:
            raise ValueError('JUDGMENT_REFERENCE_MISMATCH')
    labels = judgments.judgments
    complete = len(labels) == len(run.items)
    return {
        'status': 'structurally_valid', 'source_files_modified': False,
        'dataset_status': dataset.status, 'declared_review_status': dataset.review_status,
        'review_status_independently_verified': False,
        'scenario_reference_counts': {x.scenario_id: len(x.reference_risks) for x in dataset.scenarios},
        'representative_risk_count': sum(len(x.reference_risks) for x in dataset.scenarios),
        'result_stage': run.result_stage, 'returned_slots': len(run.items),
        'unfilled_slots': run.top_k - len(run.items),
        'relevance_counts': {str(v): sum(x.relevance == v for x in labels) for v in (0, 1, 2)},
        'pending_relevance_count': sum(x.label_status == 'pending' for x in labels),
        'unjudged_relevance_count': sum(x.label_status == 'unjudged' for x in labels) + len(run.items) - len(labels),
        'relevance_labels_complete': complete and all(x.label_status == 'judged' for x in labels),
        'representative_matches_complete': complete and all(x.representative_match_status == 'judged' for x in labels),
        'condition_labels_complete': complete and all(x.condition_alignment != 'unknown' for x in labels),
        'semantic_groups_complete': complete and all(x.semantic_group_id is not None for x in labels),
        'provenance_links_checked': True, 'direct_evidence_verified': False,
        'performance_metrics_calculated': False, 'serving_changed': False,
        'dataset_sha256': digest(dataset.model_dump()), 'run_sha256': digest(run.model_dump()),
        'notice': '연결·형식 검증입니다. 대표 위험요인 정답 확정, 직접 관련성 판정 또는 모델 선정 결과가 아닙니다.',
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='비공개 체크리스트 평가자료 읽기 전용 인계 검증')
    for name in ('dataset', 'run', 'judgments', 'documents'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        from .corpus_snapshot import read_corpus_snapshot
        raw_dataset, _ = load_private_json(args.dataset)
        dataset = ChecklistDataset.model_validate(raw_dataset)
        raw_run, _ = load_private_json(args.run)
        run = (run_from_candidate_snapshot(raw_run, dataset.dataset_version)
               if raw_run.get('contract_version') == CONTRACT_VERSION else ChecklistRun.model_validate(raw_run))
        raw_labels, _ = load_private_json(args.judgments)
        labels = JudgmentSet.model_validate(raw_labels)
        documents, corpus_hash = read_corpus_snapshot(args.documents)
        report = inspect_checklist_handoff(dataset, run, labels, documents, corpus_hash)
    except (OSError, ValueError, TypeError, KeyError, RecursionError, DomainError):
        print(json.dumps({'status': 'invalid_handoff', 'source_files_modified': False}))
        return 2
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
