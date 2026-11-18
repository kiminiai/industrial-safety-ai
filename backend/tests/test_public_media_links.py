import hashlib
import json
import pytest
from app.public_media_links import load_catalog, discover


def snapshot(tmp_path, items):
    raw=json.dumps({'header':{'resultCode':'00'},'body':{'totalCount':len(items),'items':{'item':items}}}).encode()
    digest=hashlib.sha256(raw).hexdigest()
    (tmp_path/(digest+'.bin')).write_bytes(raw)
    (tmp_path/'manifest.json').write_text(json.dumps({'raw_sha256':digest}))
    receipt=tmp_path/'receipt.json'
    receipt.write_text(json.dumps({'status':'complete','source_id':'kosha-media-links-15139398','records':len(items),
        'pages':[{'page':1,'records':len(items),'raw_sha256':digest,'manifest_filename':'manifest.json'}]}))
    return receipt, digest


def test_reference_only_bounded_search(tmp_path,monkeypatch):
    items=[{'MED_SJ_NM':f'지게차 운반 {i}','MED_URL':f'https://example.org/{i}','MED_COMPY_DY':'20260101'} for i in range(7)]
    receipt,_=snapshot(tmp_path,items)
    monkeypatch.setenv('PUBLIC_MEDIA_RECEIPT_PATH',str(receipt))
    result=discover('지게차 운반')
    assert result['matched_records']==7 and len(result['items'])==5
    assert result['audit']['source_records']==7
    assert result['generation_ready'] is False
    assert all(r['approved'] is False and r['automatic_adoption_allowed'] is False for r in result['items'])
    assert discover('추락')['state']=='no_title_match'


def test_corruption_fails_closed(tmp_path,monkeypatch):
    receipt,digest=snapshot(tmp_path,[{'MED_SJ_NM':'운반','MED_URL':'https://example.org'}])
    (tmp_path/(digest+'.bin')).write_bytes(b'changed')
    monkeypatch.setenv('PUBLIC_MEDIA_RECEIPT_PATH',str(receipt))
    assert discover('운반')['state']=='snapshot_unavailable'


def test_duplicate_source_record_rejected(tmp_path):
    item={'MED_SJ_NM':'운반','MED_URL':'https://example.org'}
    receipt,_=snapshot(tmp_path,[item,item])
    with pytest.raises(ValueError,match='Duplicate'):
        load_catalog(str(receipt))


def test_unsafe_links_excluded(tmp_path,monkeypatch):
    receipt,_=snapshot(tmp_path,[{'MED_SJ_NM':'운반','MED_URL':url} for url in
        ['javascript:alert(1)','https://example.org/?serviceKey=private','https://user:pw@example.org']])
    monkeypatch.setenv('PUBLIC_MEDIA_RECEIPT_PATH',str(receipt))
    result=discover('운반')
    assert result['audit']['rejected_records']==3 and result['items']==[]


def test_partial_receipt_rejected(tmp_path):
    receipt,_=snapshot(tmp_path,[])
    data=json.loads(receipt.read_text());data['status']='partial'
    receipt.write_text(json.dumps(data))
    with pytest.raises(ValueError):load_catalog(str(receipt))


def test_unconfigured(monkeypatch):
    monkeypatch.delenv('PUBLIC_MEDIA_RECEIPT_PATH',raising=False)
    assert discover('운반')['state']=='not_configured'
