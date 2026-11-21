"""Explicitly reviewed K01 references. Never fills measures or generation context."""
import copy
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re

SOURCE_URL = 'https://www.data.go.kr/data/15163146/fileData.do'
SOURCE_SHA256 = 'c33663ff811cc9571a318ff119632c51115f5af5de76c324d608402a3fd1eff5'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def parse_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result: raise ValueError('Duplicate JSON key')
            result[key] = value
        return result
    def constant(value): raise ValueError('Nonfinite JSON value')
    return json.loads(raw.decode('utf-8-sig'), object_pairs_hook=pairs, parse_constant=constant)


class ReviewedReferenceCases:
    def __init__(self, handoff_raw, csv_raw, approval_raw, *, expected_source_sha256=SOURCE_SHA256):
        if any(len(raw)>8*1024*1024 for raw in (handoff_raw,csv_raw,approval_raw)):
            raise ValueError('Reference file too large')
        if sha(csv_raw) != expected_source_sha256: raise ValueError('K01 source changed')
        handoff, approvals = parse_json(handoff_raw), parse_json(approval_raw)
        if not isinstance(handoff,dict) or not isinstance(approvals,dict):
            raise ValueError('Reference manifests must be JSON objects')
        if not isinstance(handoff.get('items'),list) or not isinstance(approvals.get('reviews'),list):
            raise ValueError('Reference records must be arrays')
        if (handoff.get('schema_version')!='safemate-kosha-candidates-0.1'
                or handoff.get('status')!='analysis_only_not_deployed'
                or handoff.get('all_records_unapproved') is not True):
            raise ValueError('Expected original unapproved analyst handoff')
        if (set(approvals)!={'contract_version','handoff_sha256','source_sha256','reviews'}
                or approvals['contract_version']!='reviewed-kosha-references-v1'
                or approvals['handoff_sha256']!=sha(handoff_raw)
                or approvals['source_sha256']!=sha(csv_raw)):
            raise ValueError('Approval manifest does not bind the original files')
        rows=list(csv.DictReader(io.StringIO(csv_raw.decode('cp949'),newline='')))
        candidates={}
        sources=set()
        for item in handoff['items']:
            source=item['source_id']
            if not isinstance(source,str) or not source.strip() or source in sources:
                raise ValueError('Duplicate or invalid company source ID')
            sources.add(source)
            if (item['risk_level_original']!='상' or item['current_measure_original'] is not None
                    or item['review_status'] not in ('not_approved','pending_human_review')
                    or item['auto_apply_to_current_measure'] is not False
                    or item['auto_append_to_llm_context'] is not False):
                raise ValueError('Unapproved handoff safeguards changed')
            for case in item['reference_candidates']:
                ident=case['source_case_id']
                match=re.fullmatch(r'K01-(\d{4})',ident)
                if not match or case['review_status']!='not_approved':
                    raise ValueError('Invalid K01 candidate identity or status')
                number=int(match[1])
                if (not 1<=number<=len(rows) or type(case['source_csv_physical_row']) is not int
                        or case['source_csv_physical_row']!=number+1
                        or case['source_title']!=rows[number-1]['재해구분(제목)']
                        or case['source_url']!=SOURCE_URL):
                    raise ValueError('Candidate differs from pinned official CSV')
                key=(source,ident)
                if key in candidates: raise ValueError('Duplicate source/case pair')
                candidates[key]=case
        self._by_source={}
        seen=set()
        for review in approvals['reviews']:
            if set(review)!={'source_id','source_case_id','decision','reviewer','reviewed_at','applicability_note'}:
                raise ValueError('Unexpected approval fields')
            key=(review['source_id'],review['source_case_id'])
            if key in seen or key not in candidates: raise ValueError('Duplicate or unknown review target')
            seen.add(key)
            if review['decision'] not in ('approved_for_reference','rejected','deferred'):
                raise ValueError('Unknown human decision')
            if any(not isinstance(review[k],str) or not review[k].strip() or len(review[k])>2000
                   for k in ('reviewer','reviewed_at','applicability_note')):
                raise ValueError('Human review record incomplete')
            stamp=datetime.fromisoformat(review['reviewed_at'].replace('Z','+00:00'))
            if stamp.tzinfo is None or stamp>datetime.now(timezone.utc):
                raise ValueError('Review timestamp must be actual and timezone aware')
            if review['decision']!='approved_for_reference': continue
            case=candidates[key]
            self._by_source.setdefault(key[0],[]).append({
                'company_source_id':key[0], 'source_case_id':key[1],
                'source_csv_physical_row':case['source_csv_physical_row'],
                'source_title':case['source_title'], 'source_url':SOURCE_URL,
                'provider':'한국산업안전보건공단', 'source_sha256':sha(csv_raw),
                'review_status':'reviewed_for_reference', 'reviewed_at':review['reviewed_at'],
                'applicability_note':review['applicability_note'],
                'auto_apply':False, 'auto_append_to_llm_context':False,
                'current_measures_verified':False})
        self.summary={'status':'ready','candidate_pairs':len(candidates),
            'approved_pairs':sum(map(len,self._by_source.values())),
            'handoff_sha256':sha(handoff_raw),'source_sha256':sha(csv_raw),
            'approval_sha256':sha(approval_raw)}

    def for_sources(self, source_ids):
        return copy.deepcopy([case for source in dict.fromkeys(source_ids)
                              for case in self._by_source.get(source,[])])


def from_environment():
    names=('SAFEMATE_KOSHA_CANDIDATES','SAFEMATE_KOSHA_SOURCE_CSV','SAFEMATE_KOSHA_REVIEWS')
    paths=[os.environ.get(name) for name in names]
    if not any(paths): return None
    if not all(paths): raise ValueError('Complete private review paths required')
    def read(path):
        with Path(path).open('rb') as stream:
            raw=stream.read(8*1024*1024+1)
        if len(raw)>8*1024*1024: raise ValueError('Reference file too large')
        return raw
    return ReviewedReferenceCases(*(read(path) for path in paths))
