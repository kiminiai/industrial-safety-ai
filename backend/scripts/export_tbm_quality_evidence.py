"""Export exact saved TBM revisions from a frozen, explicitly linked participant index (GET only)."""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
from urllib.parse import quote, urlsplit
import xml.etree.ElementTree as ET
import zipfile

import httpx

from scripts.check_role_login import checked
from scripts.export_participant_quality import read_snapshot, prepare_packets


def select_attempts(values, participants):
    prepare_packets(values, participants)  # Validate the original complete cohort, including excluded automation counts.
    events = values['events_for_review.json']
    selected = {}
    for attempt in values['attempts.json']:
        if attempt['flow_id'] != 'tbm':
            continue
        key = attempt['attempt_id']
        if key in selected:
            raise ValueError('Ambiguous TBM attempt identifier across participants')
        rows = [e for e in events if e['participant_code'] == attempt['participant_code']
                and e['attempt_id'] == key and e['flow_id'] == 'tbm']
        if (not rows or not attempt['flow_version'].startswith('tbm-reference-v1-') or
                attempt['flow_version'].endswith('-verification') or
                any((e['flow_version'], e['ui_version']) != (attempt['flow_version'], attempt['ui_version']) for e in rows)):
            raise ValueError('TBM events and frozen attempt version disagree')
        selected[key] = {**{k: attempt[k] for k in ('participant_code', 'attempt_id', 'flow_version', 'ui_version')},
                         'actor_key': rows[0]['actor_key']}
    observed = {e['attempt_id'] for e in events if e['flow_id'] == 'tbm'}
    if not selected or set(selected) != observed:
        raise ValueError('TBM attempt coverage differs from the frozen events')
    return selected


def pptx_summary(content):
    if len(content) > 16*1024*1024:
        raise ValueError('PPTX export too large')
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        slides = [n for n in archive.namelist() if re.fullmatch(r'ppt/slides/slide[0-9]+\.xml', n)]
        if (not slides or '[Content_Types].xml' not in archive.namelist() or
                sum(i.file_size for i in archive.infolist()) > 64*1024*1024 or archive.testzip() is not None):
            raise ValueError('Invalid PPTX export')
        pictures = sum(len(ET.fromstring(archive.read(name)).findall('.//{http://schemas.openxmlformats.org/presentationml/2006/main}pic'))
                       for name in slides)
    return {'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest(),
            'slides': len(slides), 'picture_objects': pictures}


def collect(client, selected, links):
    attempts = {key: {**a, 'linkage_basis': 'client_reported_at_save', 'references': [],
                     'actor_ownership_verified': False} for key, a in selected.items()}
    seen, exports = set(), {}
    for link in links:
        aid, document, version = link['attempt_id'], link['id'], link['version']
        if (aid not in selected or not isinstance(document, str) or not 1 <= len(document) <= 120
                or type(version) is not int or version < 1 or (document, version) in seen):
            raise ValueError('Unrelated or duplicate immutable TBM link')
        seen.add((document, version))
        expected = {k: selected[aid][k] for k in ('attempt_id', 'flow_version', 'ui_version')}
        record = {'tbm_id': document, 'tbm_version': version,
                  'context_conflict': any(link[k] != expected[k] for k in expected),
                  'revision_exists_verified': False}
        attempts[aid]['references'].append(record)
        if record['context_conflict']:
            continue  # Do not retrieve or attribute another version's business contents.
        path = '/tbm/api/documents/'+quote(document, safe='')
        response = client.get(path+'/measurement-context', params={'version': version})
        if response.status_code == 404:
            record['revision_missing'] = True
            continue
        context = checked(response)
        if (context.get('contract_version') != 'tbm-reference-measurement-v1' or
                (context.get('tbm_id'), context.get('tbm_version')) != (document, version) or
                context.get('measurement_context') != expected or context.get('revision_exists_verified') is not True):
            raise ValueError('TBM context does not match its frozen reference')
        snapshot = checked(client.get(path, params={'version': version}))
        if ((snapshot.get('tbm_id'), snapshot.get('version')) != (document, version) or
                snapshot.get('measurement_context') != expected):
            raise ValueError('TBM immutable snapshot identity differs')
        record.update(revision_exists_verified=True, snapshot=snapshot, measurement_context=context,
            original_generated_text_available=bool(snapshot.get('original_review_text')),
            stored_lesson_available=bool(snapshot.get('lesson')),
            original_preview_reconstructed=False, quality_passed=None)
        ppt = client.get(path+'/export.pptx', params={'version': version})
        if ppt.status_code in (404, 422):
            record['pptx'] = {'available': False, 'http_status': ppt.status_code}
            continue  # Preserve historical validation failures; never regenerate or relax checks.
        ppt.raise_for_status()
        metadata = pptx_summary(ppt.content)
        filename = f'document-{len(exports)+1:02d}-v{version}.pptx'
        exports[filename] = ppt.content
        record['pptx'] = {'available': True, 'file': filename, **metadata,
                         'export_basis': 'current_exporter_from_frozen_revision',
                         'historical_download_identical_verified': False}
    return {'contract_version': 'participant-tbm-quality-evidence-v1', 'attempts': list(attempts.values()),
        'model_called': False, 'business_writes_requested': False, 'scores_assigned': False,
        'participant_identity_verified': False, 'training_performed_verified': False,
        'approval_verified': False, 'preparation_activity_seconds': None, 'quality_passed': None}, exports


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('snapshot', 'links', 'output'):
        parser.add_argument('--'+name, required=True, type=Path)
    parser.add_argument('--participant', action='append', required=True)
    parser.add_argument('--origin', required=True)
    args = parser.parse_args(argv)
    try:
        origin = urlsplit(args.origin)
        if (origin.scheme != 'https' or not origin.hostname or origin.username or origin.password
                or origin.path not in ('', '/') or origin.query or origin.fragment):
            raise ValueError('Use an explicitly selected HTTPS origin')
        output = args.output.resolve()
        if (output.exists() or any(p.lower().startswith('onedrive') for p in output.parts) or
                any((p/'.git').exists() for p in (output, *output.parents))):
            raise ValueError('Use a new private destination outside Git and OneDrive')
        values, hashes = read_snapshot(args.snapshot)
        selected = select_attempts(values, args.participant)
        index = json.loads(args.links.read_text(encoding='utf-8-sig'))
        if index['source_hashes'] != hashes or not isinstance(index['rows'], list) or len(index['rows']) > 1000:
            raise ValueError('Stored-link index differs from the exact source snapshot')
        count = [0]
        def read_only(request):
            if request.method != 'GET':
                raise ValueError('Only GET requests are allowed')
            count[0] += 1
        with httpx.Client(base_url=args.origin.rstrip('/'), trust_env=False, follow_redirects=False,
                timeout=60, event_hooks={'request': [read_only]}) as client:
            packet, exports = collect(client, selected, index['rows'])
        packet.update(source_snapshot_hashes=hashes,
            stored_link_index_sha256=hashlib.sha256(args.links.read_bytes()).hexdigest(),
            source_snapshot_kst=values['summary.json']['snapshot_kst'],
            retrieved_at_utc=datetime.now(timezone.utc).isoformat())
        refs = [r for a in packet['attempts'] for r in a['references']]
        summary = {'completed': True, 'participants': len(args.participant), 'tbm_attempts': len(selected),
            'stored_links': len(refs), 'verified_revisions': sum(r['revision_exists_verified'] for r in refs),
            'context_conflicts': sum(r['context_conflict'] for r in refs),
            'attempts_without_stored_links': sum(not a['references'] for a in packet['attempts']),
            'original_generated_texts': sum(r.get('original_generated_text_available', False) for r in refs),
            'pptx_exports': len(exports), 'get_requests': count[0], 'scores_assigned': False,
            'model_called': False, 'business_writes_requested': False}
        output.mkdir(parents=True, exist_ok=False)
        for name, value in (('tbm-quality-evidence.json', packet), ('summary.json', summary)):
            (output/name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
        for name, data in exports.items():
            (output/name).write_bytes(data)
        (output/'README.txt').write_text(
            '비공개 TBM 품질 검토 원안·저장 버전·PPT입니다. 회사 문장·작성 정보가 포함될 수 있어 공개 업로드하지 마세요.\n'
            '저장 당시의 측정ID·흐름/화면 버전으로만 연결했습니다. 시간이나 문장 유사도로 추정하지 않았습니다.\n'
            'PPT는 현재 출력기로 해당 불변 버전을 출력한 파일입니다. 시험 당일 다운로드 파일과 바이트·배치가 같다는 검증은 아닙니다.\n'
            '연결 없음·컨텍스트 충돌·404·PPT 검증 실패는 그대로 보존합니다. 실제 소유자·교육 실시·안전성·준비시간은 미확인입니다.\n',
            encoding='utf-8')
        manifest = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in output.iterdir() if p.is_file()}
        (output/'sha256.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
        print(json.dumps(summary))
        return 0
    except (OSError, ValueError, KeyError, TypeError, AssertionError, httpx.HTTPError, zipfile.BadZipFile, ET.ParseError):
        print(json.dumps({'completed': False, 'private_details_redacted': True}))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
