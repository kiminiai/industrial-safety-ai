import copy
import hashlib
import io
import json
import zipfile

import httpx
import pytest

from scripts import export_tbm_quality_evidence as tool
from test_export_participant_quality import snapshot as assessment_snapshot, write_snapshot


def snapshot():
    values = assessment_snapshot()
    for code, actor, aid in [('T02', 'a'*64, 'tbm-first'), ('T03', 'b'*64, 'tbm-other')]:
        event = {'participant_code': code, 'actor_key': actor, 'event_id': 'event-'+aid,
            'attempt_id': aid, 'flow_id': 'tbm', 'flow_version': 'tbm-reference-v1-unclassified',
            'ui_version': 'ui-tbm', 'received_at': 200,
            'category': 'participant_account_unverified'}
        values['events_for_review.json'].append(event)
        values['attempts.json'].append({k: event[k] for k in (
            'participant_code', 'attempt_id', 'flow_id', 'flow_version', 'ui_version')})
    values['summary.json'].update(review_events=5, all_events=6)
    for row in values['summary.json']['accounts']:
        row['events'] += 1
    return values


def link():
    return {'id': 'document-1', 'version': 1, 'attempt_id': 'tbm-other',
            'flow_version': 'tbm-reference-v1-unclassified', 'ui_version': 'ui-tbm'}


def pptx():
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w') as z:
        z.writestr('[Content_Types].xml', '<Types/>')
        z.writestr('ppt/slides/slide1.xml',
            '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:pic/></p:sld>')
    return output.getvalue()


def client_handler(missing=False, export_status=200, wrong=None):
    calls = []
    context = {k: link()[k] for k in ('attempt_id', 'flow_version', 'ui_version')}
    def handler(request):
        calls.append((request.method, request.url.path, request.url.params.get('version')))
        if request.url.path.endswith('/measurement-context'):
            if missing:
                return httpx.Response(404)
            return httpx.Response(200, json={'contract_version': 'tbm-reference-measurement-v1',
                'tbm_id': 'wrong' if wrong == 'context' else 'document-1', 'tbm_version': 1,
                'measurement_context': context, 'revision_exists_verified': True})
        if request.url.path.endswith('/export.pptx'):
            return httpx.Response(export_status, content=pptx() if export_status == 200 else b'not exportable')
        return httpx.Response(200, json={'tbm_id': 'wrong' if wrong == 'snapshot' else 'document-1',
            'version': 1, 'measurement_context': context, 'original_review_text': 'original generated text',
            'lesson': {'version': 'historical-version'}, 'reviewed': False,
            'education': {'sections': [{'text': 'later reviewed text'}]}, 'references': [{'id': 'source-1'}]})
    return handler, calls


def test_tbm_uses_its_own_frozen_contract_and_rejects_cross_version_attempts():
    values = snapshot()
    selected = tool.select_attempts(values, ['T02', 'T03'])
    assert len(selected) == 2
    values['events_for_review.json'][-1]['ui_version'] = 'different-ui'
    with pytest.raises(ValueError):
        tool.select_attempts(values, ['T02', 'T03'])


@pytest.mark.parametrize('missing,export_status', [(False, 200), (True, 200), (False, 422)])
def test_exact_revisions_original_text_and_export_failure_are_preserved(missing, export_status):
    selected = tool.select_attempts(snapshot(), ['T02', 'T03'])
    before = copy.deepcopy(selected)
    handler, calls = client_handler(missing, export_status)
    with httpx.Client(base_url='https://synthetic.invalid', transport=httpx.MockTransport(handler)) as client:
        result, exports = tool.collect(client, selected, [link()])
    assert selected == before
    assert len(result['attempts']) == 2 and not result['attempts'][0]['references']
    assert result['quality_passed'] is None and result['training_performed_verified'] is False
    assert result['scores_assigned'] is False and result['model_called'] is False
    assert all(method == 'GET' and version == '1' for method, _, version in calls)
    record = result['attempts'][1]['references'][0]
    if missing:
        assert record['revision_missing'] and not exports
    else:
        assert record['snapshot']['original_review_text'] == 'original generated text'
        assert record['snapshot']['education']['sections'][0]['text'] == 'later reviewed text'
        assert record['pptx']['available'] == (export_status == 200)
        if exports:
            assert record['pptx']['slides'] == record['pptx']['picture_objects'] == 1
            assert record['pptx']['export_basis'] == 'current_exporter_from_frozen_revision'
            assert record['pptx']['historical_download_identical_verified'] is False


@pytest.mark.parametrize('wrong', ['context', 'snapshot'])
def test_api_identity_mismatch_does_not_create_success_evidence(wrong):
    handler, _ = client_handler(wrong=wrong)
    with httpx.Client(base_url='https://synthetic.invalid', transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError):
            tool.collect(client, tool.select_attempts(snapshot(), ['T02', 'T03']), [link()])


def test_context_conflict_is_unknown_without_fetching_the_other_business_document():
    selected = tool.select_attempts(snapshot(), ['T02', 'T03'])
    mismatch = {**link(), 'ui_version': 'older-ui'}
    with httpx.Client(base_url='https://synthetic.invalid', transport=httpx.MockTransport(
            lambda request: pytest.fail('Conflicted reference must not fetch contents'))) as client:
        result, exports = tool.collect(client, selected, [mismatch])
    assert result['attempts'][1]['references'][0]['context_conflict'] is True
    assert not exports


def test_cli_verifies_source_index_hashes_and_preserves_private_files(tmp_path, monkeypatch, capsys):
    source, output = tmp_path/'snapshot', tmp_path/'private'
    write_snapshot(source, snapshot())
    _, hashes = tool.read_snapshot(source)
    index = tmp_path/'index.json'
    index.write_text(json.dumps({'source_hashes': hashes, 'rows': [link()]}))
    handler, calls = client_handler()
    original = httpx.Client
    monkeypatch.setattr(tool.httpx, 'Client', lambda **kwargs:
                        original(**kwargs, transport=httpx.MockTransport(handler)))
    args = ['--snapshot', str(source), '--links', str(index), '--participant', 'T02',
            '--participant', 'T03', '--origin', 'https://synthetic.invalid', '--output', str(output)]
    assert tool.main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report['verified_revisions'] == report['pptx_exports'] == 1
    assert report['attempts_without_stored_links'] == 1
    assert report['get_requests'] == 3
    for name, digest in json.loads((output/'sha256.json').read_text()).items():
        assert hashlib.sha256((output/name).read_bytes()).hexdigest() == digest
    assert tool.main(args) == 2 and len(calls) == 3
    index.write_text(json.dumps({'source_hashes': {}, 'rows': [link()]}))
    args[-1] = str(tmp_path/'new-private')
    assert tool.main(args) == 2 and not (tmp_path/'new-private').exists() and len(calls) == 3
