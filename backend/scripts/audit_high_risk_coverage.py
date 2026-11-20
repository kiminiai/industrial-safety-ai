"""Offline inventory of historical high-grade equipment matches; not a recommender."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re


def audit(documents, equipment):
    """Reproduce only the analyst's literal equipment eligibility rule, without ranking."""
    if not isinstance(documents, list) or not documents:
        raise ValueError('A nonempty document list is required.')
    if (not isinstance(equipment, list) or not equipment or len(equipment) > 100
            or any(not isinstance(e, str) or not e.strip() or len(e) > 100
                   or any(ord(c) < 32 for c in e) for e in equipment)
            or len(set(equipment)) != len(equipment)):
        raise ValueError('Supply unique nonempty equipment names.')
    seen = set()
    high = []
    levels = Counter()
    source_count = 0
    for doc in documents:
        if not isinstance(doc, dict):
            raise ValueError('Invalid document.')
        ident, meta = doc.get('document_id'), doc.get('metadata')
        if not isinstance(ident, str) or not ident or ident in seen or not isinstance(meta, dict):
            raise ValueError('Invalid or duplicate document identity.')
        seen.add(ident)
        count, ids, records = doc.get('source_count'), doc.get('source_ids'), doc.get('source_records')
        if (type(count) is not int or count < 1 or not isinstance(ids, list)
                or not isinstance(records, list) or len(ids) != count or len(records) != count
                or any(not isinstance(r, dict) or r.get('source_id') != sid
                       for sid, r in zip(ids, records))):
            raise ValueError('Source count and identity references do not match.')
        source_count += count
        level = meta.get('risk_level')
        if level is not None and not isinstance(level, str):
            raise ValueError('Invalid historical grade.')
        work = meta.get('work_step')
        if work is not None and not isinstance(work, str):
            raise ValueError('Invalid work field.')
        levels[level if level is not None else '(missing)'] += 1
        # Deliberately identical to the proposal: no hidden normalization or synonym expansion.
        if level == '상':
            high.append(doc)
    coverage = []
    for item in equipment:
        matches = [d for d in high if item in (d['metadata'].get('work_step') or '')]
        coverage.append({'equipment': item, 'eligible_document_count': len(matches),
            'eligible_document_ids': [d['document_id'] for d in matches],
            'candidate_order': 'source_order_not_relevance_rank',
            'zero_matches_means': 'no_literal_historical_match_not_no_risk'})
    return {'contract': 'historical-high-grade-coverage-v1', 'document_count': len(documents),
        'source_record_count': source_count, 'historical_grade_document_counts': dict(levels),
        'historical_high_documents': len(high),
        'historical_high_source_records': sum(d['source_count'] for d in high),
        'high_missing_current_measure': sum(not d['metadata'].get('current_measure') for d in high),
        'high_missing_additional_measure': sum(not d['metadata'].get('additional_measure') for d in high),
        'equipment_coverage': coverage, 'risk_grade_repredicted': False,
        'relevance_or_safety_evaluated': False, 'ranker_called': False, 'model_called': False,
        'production_api_changed': False, 'top5_comparison_performed': False,
        'matching_rule': 'risk_level equals Korean 상; equipment literal substring of work_step',
        'private_review_only': True}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', required=True, type=Path)
    parser.add_argument('--expected-sha256', required=True)
    parser.add_argument('--equipment', action='append', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.output.exists():
            raise ValueError('Output already exists.')
        if not re.fullmatch(r'[0-9a-f]{64}', args.expected_sha256):
            raise ValueError('Invalid expected checksum.')
        raw = args.data.read_bytes()
        if len(raw) > 32 * 1024 * 1024 or hashlib.sha256(raw).hexdigest() != args.expected_sha256:
            raise ValueError('Corpus checksum or size mismatch.')
        documents = [json.loads(line) for line in raw.decode('utf-8-sig').splitlines() if line.strip()]
        report = audit(documents, args.equipment)
        report['corpus_sha256'] = args.expected_sha256
        args.output.mkdir(parents=True, exist_ok=False)
        payload = (json.dumps(report, ensure_ascii=False, indent=2)+'\n').encode('utf-8')
        (args.output/'coverage.json').write_bytes(payload)
        (args.output/'sha256.json').write_text(json.dumps({'coverage.json': hashlib.sha256(payload).hexdigest()}), encoding='utf-8')
        print(json.dumps({'verified': True, 'document_count': len(documents),
            'historical_high_documents': report['historical_high_documents'],
            'equipment_counts': {x['equipment']: x['eligible_document_count'] for x in report['equipment_coverage']},
            'production_api_changed': False, 'ranker_called': False}, ensure_ascii=False))
        return 0
    except (ValueError, OSError, UnicodeError, TypeError) as exc:
        print(json.dumps({'verified': False, 'error_type': type(exc).__name__, 'details_redacted': True}))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
