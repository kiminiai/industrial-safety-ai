import copy
import json
import zipfile
from pathlib import Path
import pytest
from app.ingest import HEADERS, ingest, load_xlsx
from app.db import Database


def test_reimport_is_idempotent(client,source_bundle):
    result=ingest(client.app.state.repository.db,source_bundle)
    assert result['inserted']==0 and result['skipped']==2
    assert client.app.state.repository.summary()['source_records']==2

def test_raw_values_not_interpreted(client,source_bundle):
    with client.app.state.repository.db.session() as c:
        r=[json.loads(x[0]) for x in c.execute('SELECT raw_json FROM source_records ORDER BY source_row')]
    assert r==source_bundle['records']
    assert r[0]['위험등급']=='미평가' and r[0]['현재 안전조치'] is None

@pytest.mark.parametrize('change',['headers','duplicate_id','duplicate_row','missing','numeric','wrong_hash','hash_collision'])
def test_bad_bundle_does_not_mutate(client,source_bundle,change):
    b=copy.deepcopy(source_bundle)
    if change=='headers': b['headers']=[]
    elif change=='duplicate_id': b['records'][1]['관리번호']=b['records'][0]['관리번호']
    elif change=='duplicate_row':
        for r in b['records']: r['_source_row']=2
    elif change=='missing': b['records'][0]['작업 단계']=None
    elif change=='numeric': b['records'][0]['현재 안전조치']=1
    elif change=='wrong_hash': b['sha256']='x'
    elif change=='hash_collision': b['records'][0]['현재 안전조치']='변경'
    with pytest.raises(ValueError): ingest(client.app.state.repository.db,b)
    assert client.app.state.repository.summary()['source_records']==2


def test_xlsx_reader_preserves_empty(tmp_path):
    from xml.sax.saxutils import escape
    p=tmp_path/'synthetic.xlsx'
    rows=[HEADERS,['SYN-001','가상 작업','가상 위험','가상 유형',None,None,'미평가','가상']]
    xml=[]
    for ri,row in enumerate(rows,1):
        cells=''.join(f'<c r="{chr(65+i)}{ri}" t="inlineStr"><is><t>{escape(v)}</t></is></c>' for i,v in enumerate(row) if v is not None)
        xml.append(f'<row r="{ri}">{cells}</row>')
    with zipfile.ZipFile(p,'w') as z:
        z.writestr('xl/workbook.xml','<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="synthetic" sheetId="1" r:id="r1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels','<Relationships><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml','<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'+''.join(xml)+'</sheetData></worksheet>')
    b=load_xlsx(p)
    assert b['records'][0]['현재 안전조치'] is None and b['records'][0]['위험등급']=='미평가'


def test_ingestion_uses_bounded_batches(tmp_path, source_bundle):
    import copy
    import hashlib
    from sqlalchemy import event
    from app.db import Database
    bundle=copy.deepcopy(source_bundle)
    first=bundle['records'][0]
    bundle['records']=[dict(first, **{'관리번호':f'bulk-{i}'}) for i in range(501)]
    bundle['sha256']=hashlib.sha256(b'synthetic batch fixture').hexdigest()
    db=Database.for_test(tmp_path/'batch.db');db.initialize()
    calls=[]
    def capture(c,cur,stmt,params,ctx,many):
        if stmt.lstrip().upper().startswith('INSERT'):calls.append((stmt,many))
    event.listen(db.engine,'before_cursor_execute',capture)
    try:
        result=ingest(db,bundle)
        assert result['inserted']==501
        assert len(calls)<=20
        assert sum(many for _,many in calls)>=15
        assert ingest(db,bundle)['inserted']==0
    finally:db.close()


@pytest.mark.parametrize('kind', ['n', 'b', 'e', 'd'])
def test_xlsx_reader_rejects_non_text_cell_types(tmp_path, kind):
    source = tmp_path / 'synthetic.xlsx'
    test_xlsx_reader_preserves_empty(tmp_path)
    with zipfile.ZipFile(source) as original:
        entries = {name: original.read(name) for name in original.namelist()}
    sheet = entries['xl/worksheets/sheet1.xml']
    old = b'<c r="A2" t="inlineStr"><is><t>SYN-001</t></is></c>'
    assert old in sheet
    entries['xl/worksheets/sheet1.xml'] = sheet.replace(
        old, ('<c r="A2" t="' + kind + '"><v>1</v></c>').encode())
    with zipfile.ZipFile(source, 'w') as changed:
        for name, payload in entries.items():
            changed.writestr(name, payload)
    with pytest.raises(ValueError, match='Expected text cells'):
        load_xlsx(source)
