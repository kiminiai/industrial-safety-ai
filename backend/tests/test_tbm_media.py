"""Synthetic original images only. No external downloads or inferred reuse permission."""
import base64
from copy import deepcopy
import hashlib
import io
import json
import os
import zipfile
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation

from app.main import create_app
from app.db import Database
from app import tbm_schema
from app.migration import backup_snapshot, restore_snapshot
from app.tbm_media import MediaSnapshot, MediaCatalog, MediaSelection, digest
from app.tbm_models import EducationContent
from app.tbm_repository import TBMRepository
from scripts.tbm_media import make_snapshot, build_catalog
from scripts.check_tbm_download import checked_pages
from test_tbm_preparations import env, KEY, post
from test_tbm_education import generate
from test_tbm_generation import Provider


def entry(kind='image'):
    return {'media_id': 'synthetic-'+kind, 'kind': kind, 'caption': '직접 만든 합성 표시 자료. 실제 현장·교육 자료가 아닙니다.',
            'reviewed_by': 'synthetic-backend-check', 'reviewed_at': '2026-11-15T00:00:00+09:00',
            'source': {'source_id': 'synthetic-'+kind.replace('_','-'), 'title': '[합성 검증] 표시 자료',
                       'publisher': '백엔드 합성 검증', 'source_url': 'https://example.org/synthetic',
                       'usage': 'tbm', 'content_kind': 'image_dataset' if kind=='image' else 'video_link',
                       'logistics_applicability': 'applicable', 'reuse_review': 'allowed',
                       'reuse_basis': '시험 코드가 직접 만든 자료 또는 시험용 링크이며 실제 업무 자료가 아닙니다.'},
            **({'image_file':'synthetic.png'} if kind=='image' else {'video_url':'https://example.org/synthetic-video'})}


@pytest.fixture
def media_env(env, tmp_path, monkeypatch):
    _, db, _, payload = env
    image = Image.new('RGB', (40, 24), '#2277cc')
    image.save(tmp_path/'synthetic.png')
    manifest = tmp_path/'manifest.json'
    manifest.write_text(json.dumps([entry(), entry('video_link')],ensure_ascii=False),encoding='utf-8')
    catalog = tmp_path/'catalog.json'
    build_catalog(manifest, catalog)
    monkeypatch.setenv('TBM_MEDIA_CATALOG_PATH', str(catalog))
    monkeypatch.setenv('TBM_PPTX_EXPORT_ENABLED', '1')
    app = create_app(database=db, api_key=KEY)
    with TestClient(app, headers={'X-Project-Key':KEY}) as client:
        doc = generate(client, post(client, payload).json()).json()
        yield client, db, doc, catalog, tmp_path


def select(client, doc, selections=None, key='media-selection-0001'):
    if selections is None:
        selections = [{k: m[k] for k in ('media_id','sha256')} for m in client.get('/api/v1/tbm/media').json()['items']]
    return client.put(f"/api/v1/tbm/preparations/{doc['tbm_id']}/education/media",
                      json={'expected_version':doc['version'],'selections':selections}, headers={'Idempotency-Key':key})


def test_catalog_has_reviewed_metadata_preview_and_version_guards(media_env):
    c, db, doc, catalog, folder = media_env
    before = backup_snapshot(db)
    listing = c.get('/api/v1/tbm/media').json()
    assert listing['enabled'] and len(listing['items'])==2
    assert all('image_base64' not in m for m in listing['items'])
    image = listing['items'][0]
    path = '/api/v1/tbm/media/'+image['media_id']+'/image'
    result = c.get(path,params={'expected_sha256':image['sha256']})
    assert result.status_code==200 and result.content==(folder/'synthetic.png').read_bytes()
    assert result.headers['content-type']=='image/png' and result.headers['cache-control']=='no-store'
    assert c.get(path,params={'expected_sha256':'0'*64}).status_code==409
    assert c.get('/api/v1/tbm/media',headers={'X-Project-Key':'bad'}).status_code==401
    assert backup_snapshot(db)==before


def test_selected_image_video_and_credits_roundtrip_and_backup_without_catalog(media_env,monkeypatch):
    c, db, doc, catalog, folder = media_env
    response = select(c,doc)
    assert response.status_code==200,response.text
    saved = response.json()
    assert saved['version']==3 and saved['education']['format_version']=='tbm-education-v3'
    assert not saved['model_generated'] and saved['input']==doc['input'] and saved['references']==doc['references']
    assert select(c,doc).json()==saved
    assert c.get(f"/api/v1/tbm/preparations/{doc['tbm_id']}/revisions/2").json()==doc
    result=c.get(f"/api/v1/tbm/preparations/{doc['tbm_id']}/education.pptx",params={'version':3})
    assert result.status_code==200
    path=folder/'media.pptx';path.write_bytes(result.content)
    assert checked_pages(path,saved)>len(saved['education']['sections'])
    deck=Presentation(io.BytesIO(result.content))
    pictures=[s for slide in deck.slides for s in slide.shapes if s.shape_type==13]
    assert len(pictures)==1 and pictures[0].image.blob==(folder/'synthetic.png').read_bytes()
    links=[r.hyperlink.address for slide in deck.slides for s in slide.shapes if s.has_text_frame
           for p in s.text_frame.paragraphs for r in p.runs if r.hyperlink.address]
    assert 'https://example.org/synthetic-video' in links
    with zipfile.ZipFile(io.BytesIO(result.content)) as archive:
        assert not archive.testzip() and not any('vba' in n.lower() for n in archive.namelist())
        images=[n for n in archive.namelist() if n.startswith('ppt/media/')]
        assert len(images)==1 and archive.read(images[0])==(folder/'synthetic.png').read_bytes()
    target=Database.for_test(folder/'restored.sqlite')
    try:
        target.initialize();tbm_schema.initialize(target)
        restore_snapshot(target,backup_snapshot(db))
        assert backup_snapshot(target)==backup_snapshot(db)
        catalog.unlink();(folder/'synthetic.png').unlink()
        monkeypatch.delenv('TBM_MEDIA_CATALOG_PATH')
        with TestClient(create_app(database=target,api_key=KEY),headers={'X-Project-Key':KEY}) as restored:
            assert restored.get('/api/v1/tbm/media').json()=={'enabled':False,'items':[],
                'notice':'참고 이미지·영상 링크입니다. 현장 사실·안전조치 이행을 입증하지 않습니다.'}
            assert restored.get(f"/api/v1/tbm/preparations/{doc['tbm_id']}").json()==saved
            image=restored.get(f"/api/v1/tbm/preparations/{doc['tbm_id']}/media/synthetic-image/image",params={'version':3})
            assert image.content==pictures[0].image.blob
            result=restored.get(f"/api/v1/tbm/preparations/{doc['tbm_id']}/education.pptx",params={'version':3})
            assert result.status_code==200
            path.write_bytes(result.content);checked_pages(path,saved)
            selections=[{k:m[k] for k in ('media_id','sha256')} for m in saved['education']['media']]
            assert select(restored,doc,selections).json()==saved
            cleared=select(restored,saved,[],key='clear-media-0001').json()
            assert cleared['version']==4 and 'media' not in cleared['education']
            assert cleared['education']['format_version']=='tbm-education-v1'
            assert restored.get(f"/api/v1/tbm/preparations/{doc['tbm_id']}/media/synthetic-image/image",params={'version':3}).content==pictures[0].image.blob
    finally:target.close()


def test_text_edits_regeneration_and_ai_save_preserve_media_without_model_image_input(media_env,monkeypatch):
    c, db, doc, catalog, folder=media_env
    saved=select(c,doc).json()
    endpoint=f"/api/v1/tbm/preparations/{doc['tbm_id']}/education"
    sections=deepcopy(saved['education']['sections']);sections[0]['text']='사용자가 검토해 수정한 합성 문장'
    response=c.put(endpoint,json={'expected_version':3,'context_sha256':saved['education']['context_sha256'],'sections':sections},
                   headers={'Idempotency-Key':'media-text-edit-001'})
    assert response.status_code==200,response.text
    edited=response.json()
    assert edited['education']['media']==saved['education']['media']
    regenerated=generate(c,edited,key='media-template-regenerate').json()
    assert regenerated['education']['media']==saved['education']['media']
    monkeypatch.setenv('TBM_LLM_EDUCATION_ENABLED','1')
    model=Provider()
    with TestClient(create_app(database=db,api_key=KEY,draft_provider=model),headers={'X-Project-Key':KEY}) as ai:
        proposal=ai.post(endpoint+'/generate-preview',json={'expected_version':regenerated['version'],'instruction':'짧은 두 항목'}).json()
        assert 'media' not in model.calls[0][1]['current_education']
        assert 'image_base64' not in json.dumps(model.calls[0][1])
        body={k:proposal[k] for k in ('expected_version','context_sha256','sections')}
        result=ai.put(endpoint,json=body,headers={'Idempotency-Key':'media-ai-save-0001'})
        assert result.status_code==200,result.text
        final=result.json()
        assert final['model_generated'] and final['education']['format_version']=='tbm-education-v3'
        assert final['education']['media']==saved['education']['media']


def test_clients_cannot_forge_media_permissions_through_generic_update(media_env):
    c,db,doc,catalog,folder=media_env
    approved=json.loads(catalog.read_text(encoding='utf-8'))['items']
    forged=deepcopy(approved)
    forged[0]['source']['title']='클라이언트가 임의로 바꾼 제목'
    forged[0]['sha256']=digest({k:v for k,v in forged[0].items() if k!='sha256'})
    for media in (approved,forged):
        content={**doc['education'],'format_version':'tbm-education-v3','mode':'user_edited','media':media}
        before=backup_snapshot(db)
        response=c.put(f"/api/v1/tbm/preparations/{doc['tbm_id']}",json={**doc['input'],'expected_version':2,'education':content},
                       headers={'Idempotency-Key':'forged-media-update'})
        assert response.status_code==422 and response.json()['error']['code']=='TBM_MEDIA_SELECTION_REQUIRED'
        assert backup_snapshot(db)==before


def test_selection_duplicates_unknown_ids_changed_sources_and_stale_versions_leave_no_writes(media_env):
    c,db,doc,catalog,folder=media_env
    item=c.get('/api/v1/tbm/media').json()['items'][0]
    valid={k:item[k] for k in ('media_id','sha256')}
    for selections,expected in [([valid,valid],422),([{**valid,'media_id':'missing'}],404),([{**valid,'sha256':'f'*64}],409)]:
        before=backup_snapshot(db)
        assert select(c,doc,selections).status_code==expected
        assert backup_snapshot(db)==before
    assert select(c,doc).status_code==200
    before=backup_snapshot(db)
    assert select(c,doc,[],key='stale-media-change').status_code==409
    assert backup_snapshot(db)==before


@pytest.mark.parametrize('change',['pending','purpose','date','unsafe_video','mime','hash','bytes','size'])
def test_unreviewed_or_corrupt_catalogs_are_rejected(media_env,change):
    c,db,doc,catalog,folder=media_env
    data=json.loads(catalog.read_text(encoding='utf-8'))
    item=data['items'][0]
    if change=='pending':item['source']['reuse_review']='pending'
    elif change=='purpose':item['source']['usage']='risk_assessment'
    elif change=='date':item['reviewed_at']='2026-11-15T00:00:00'
    elif change=='unsafe_video':data['items'][1]['video_url']='javascript:alert(1)'
    elif change=='mime':item['mime_type']='image/jpeg'
    elif change=='hash':item['image_sha256']='0'*64
    elif change=='bytes':item['image_base64']=base64.b64encode(b'<svg>not an allowed image</svg>').decode()
    elif change=='size':item['image_base64']=base64.b64encode(b'x'*262145).decode()
    for row in data['items']:row['sha256']=digest({k:v for k,v in row.items() if k!='sha256'})
    catalog.write_text(json.dumps(data),encoding='utf-8')
    with pytest.raises(ValueError):MediaCatalog.from_path(catalog)


def test_original_image_size_and_combined_budget_and_no_overwrite(tmp_path):
    Image.frombytes('RGB',(280,280),os.urandom(280*280*3)).save(tmp_path/'synthetic.png')
    one=make_snapshot(entry(),tmp_path)
    two=make_snapshot({**entry(),'media_id':'synthetic-second'},tmp_path)
    from app.tbm_media import CatalogDocument
    cat=MediaCatalog(CatalogDocument(format_version='tbm-media-catalog-v1',items=[one,two]))
    with pytest.raises(Exception) as error:
        cat.select([MediaSelection(media_id=m.media_id,sha256=m.sha256) for m in (one,two)])
    assert getattr(error.value,'code',None)=='TBM_MEDIA_TOO_LARGE'
    manifest=tmp_path/'manifest.json';manifest.write_text(json.dumps([entry()]),encoding='utf-8')
    output=tmp_path/'catalog.json'
    assert build_catalog(manifest,output)['created']
    before=output.read_bytes()
    assert not build_catalog(manifest,output)['created']
    changed=entry();changed['caption']='다른 설명';manifest.write_text(json.dumps([changed]),encoding='utf-8')
    with pytest.raises(Exception):build_catalog(manifest,output)
    assert output.read_bytes()==before


def test_empty_media_field_does_not_change_legacy_payload_or_request_hash(media_env):
    _,_,doc,_,_=media_env
    assert 'media' not in doc['education']
    assert EducationContent.model_validate(doc['education']).model_dump(mode='json')==doc['education']
