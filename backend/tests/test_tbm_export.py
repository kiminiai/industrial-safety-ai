"""Round-trip exported files with the PowerPoint object model; synthetic data."""
import io
import zipfile
from copy import deepcopy
import pytest
from pptx import Presentation
from fastapi.testclient import TestClient
from app.main import create_app
from app.tbm_export import build_tbm_pptx, wrapped_lines
from app.errors import DomainError
from scripts.check_tbm_download import checked_pages
from test_tbm_preparations import env, post, KEY
from test_tbm_education import generate

def saved(env):
    c, db, repo, p=env
    d=post(c,p).json()
    return generate(c,d).json()

def test_roundtrip_editable_text_and_full_notes(env):
    d=saved(env)
    before=deepcopy(d)
    binary=build_tbm_pptx(d)
    deck=Presentation(io.BytesIO(binary))
    assert len(deck.slides)>=len(d['education']['sections'])
    text='\n'.join(shape.text for slide in deck.slides for shape in slide.shapes if shape.has_text_frame)
    assert '미입력' in text and '검토용 초안' in text and '실제 회의' in text
    notes='\n'.join(s.notes_slide.notes_text_frame.text for s in deck.slides)
    assert d['education']['context_sha256'] in notes
    for section in d['education']['sections']:
        assert section['text'] in notes
        for rid in section['reference_ids']: assert rid in notes
    assert d==before
    with zipfile.ZipFile(io.BytesIO(binary)) as z:
        assert not z.testzip()
        assert not any('vba' in n.lower() or n.startswith('ppt/media/') for n in z.namelist())

def test_long_input_paginated_without_loss(env):
    d=saved(env)
    original=('한글 작업조건과 변경사항\n' * 180).rstrip('\n')
    d['education']['sections'][0]['text']=original
    deck=Presentation(io.BytesIO(build_tbm_pptx(d)))
    assert len(deck.slides)>len(d['education']['sections'])
    assert original in deck.slides[0].notes_slide.notes_text_frame.text
    assert ''.join(wrapped_lines('가'*300))=='가'*300

@pytest.mark.parametrize('text',['x\x00y','\uffff','\ud800'])
def test_invalid_xml_rejected(text):
    with pytest.raises(DomainError) as exc: wrapped_lines(text)
    assert exc.value.code=='PPTX_TEXT_INVALID'


def test_verify_download_checks_continuation_text_and_each_pages_revision(env, tmp_path):
    doc = saved(env)
    doc['education']['sections'][0]['text'] = ('시험 입력 줄\n' * 32).rstrip()
    file = tmp_path / 'review.pptx'
    file.write_bytes(build_tbm_pptx(doc))
    assert checked_pages(file, doc) > len(doc['education']['sections'])
    deck = Presentation(file)
    second = deck.slides[1]
    body = second.shapes[2].text
    second.shapes[2].text = '다른 시험 문구'
    deck.save(file)
    with pytest.raises(ValueError, match='Visible text'):
        checked_pages(file, doc)
    second.shapes[2].text = body
    notes = second.notes_slide.notes_text_frame
    notes.text = notes.text.replace('문서: ', '이전 문서: ')
    deck.save(file)
    with pytest.raises(ValueError, match='revision or references'):
        checked_pages(file, doc)

def test_missing_education_and_page_limit(env):
    d=saved(env)
    original=deepcopy(d)
    d['education']=None
    with pytest.raises(DomainError) as exc: build_tbm_pptx(d)
    assert exc.value.code=='TBM_EDUCATION_REQUIRED'
    d=original
    d['education']['sections'][0]['text']='x\n'*3000
    with pytest.raises(DomainError) as exc: build_tbm_pptx(d)
    assert exc.value.code=='PPTX_SLIDE_LIMIT'

def test_invalid_note_metadata_is_not_silently_removed(env):
    d=saved(env)
    d['input']['title']='invalid\uffff'
    with pytest.raises(DomainError) as exc: build_tbm_pptx(d)
    assert exc.value.code=='PPTX_TEXT_INVALID'

def test_api_version_auth_flag_and_no_new_revision(env,monkeypatch):
    d=saved(env)
    c,db,repo,p=env
    url=f"/api/v1/tbm/preparations/{d['tbm_id']}/education.pptx"
    assert c.get(url,params={'version':2}).status_code==503
    monkeypatch.setenv('TBM_PPTX_EXPORT_ENABLED','1')
    app=create_app(database=db,api_key=KEY)
    with TestClient(app,headers={'X-Project-Key':KEY}) as enabled:
        assert enabled.get(url,params={'version':2},headers={'X-Project-Key':'bad'}).status_code==401
        assert enabled.get(url).status_code==422
        assert enabled.get(url,params={'version':1}).status_code==422
        r=enabled.get(url,params={'version':2})
        assert r.status_code==200, r.text
        assert 'presentationml.presentation' in r.headers['content-type']
        assert r.headers['x-tbm-version']=='2' and 'no-store' in r.headers['cache-control']
        assert r.headers['content-disposition'].endswith('v2.pptx"')
        assert len(Presentation(io.BytesIO(r.content)).slides)>0
        assert enabled.get(f"/api/v1/tbm/preparations/{d['tbm_id']}").json()==d
        assert enabled.get('/api/v1/capabilities').json()['tbm_preparation']['pptx'] is True
