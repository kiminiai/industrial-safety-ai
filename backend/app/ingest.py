"""Lossless enterprise XLSX/JSON ingestion. No inference or external transfer."""
import argparse
import hashlib
import json
import posixpath
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from .db import Database, now, acquire_operation_lock, database_url_from_env
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import select, insert
from . import tables as t
from .errors import DomainError

HEADERS = ['관리번호','작업 단계','유해·위험요인','사고 유형','현재 안전조치','추가 위험감소 대책','위험등급','위험성 산정내역']
NS={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',',':'))


def sha(value: str) -> str:
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def load_xlsx(path: Path) -> dict:
    """Narrow reader for the verified 8-column workbook. Reject unsupported cells.

    This is a data ingestion boundary, not a general spreadsheet engine.
    Formulas are rejected rather than trusting stale cached values.
    """
    if path.stat().st_size > 25*1024*1024:
        raise ValueError('Workbook exceeds the 25 MiB local ingestion limit.')
    with zipfile.ZipFile(path) as z:
        if sum(x.file_size for x in z.infolist()) > 150*1024*1024:
            raise ValueError('Uncompressed workbook is too large.')
        strings=[]
        if 'xl/sharedStrings.xml' in z.namelist():
            strings=[''.join(t.text or '' for t in si.findall('.//s:t',NS))
                     for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('s:si',NS)]
        book=ET.fromstring(z.read('xl/workbook.xml'))
        sheets=book.findall('s:sheets/s:sheet',NS)
        if len(sheets)!=1:
            raise ValueError('Expected one worksheet; map multi-sheet files explicitly.')
        sheet=sheets[0]
        rid=sheet.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        rels=ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))
        target=next((r.get('Target') for r in rels if r.get('Id')==rid),None)
        if target is None:
            raise ValueError('Worksheet relationship is missing.')
        name=target.lstrip('/') if target.startswith('/') else posixpath.normpath('xl/'+target)
        if not name.startswith('xl/') or '..' in name.split('/'):
            raise ValueError('Invalid worksheet path.')
        root=ET.fromstring(z.read(name))
        by_row={}
        for row in root.findall('s:sheetData/s:row',NS):
            values=[None]*8
            for cell in row.findall('s:c',NS):
                if cell.find('s:f',NS) is not None:
                    raise ValueError('Formula cells require an explicitly validated values export.')
                ref=cell.get('r','')
                letters=re.match(r'([A-Z]+)',ref)
                if not letters: raise ValueError('Invalid cell coordinate.')
                col=0
                for char in letters.group(1): col=col*26+ord(char)-64
                v=cell.find('s:v',NS)
                value=None
                kind=cell.get('t')
                if kind=='s' and v is not None: value=strings[int(v.text)]
                elif kind=='inlineStr': value=''.join(t.text or '' for t in cell.findall('.//s:t',NS))
                elif v is not None and v.text is not None:
                    if kind != 'str':
                        raise ValueError('Expected text cells in the supplied enterprise workbook.')
                    value=v.text
                if col>8:
                    if value not in (None,''): raise ValueError('Unexpected data beyond eight columns.')
                else: values[col-1]=value
            if any(v is not None for v in values): by_row[int(row.get('r'))]=values
        if by_row.get(1)!=HEADERS: raise ValueError('Header mismatch: no automatic column guessing.')
        return {'source_name':path.name,'sheet_name':sheet.get('name'),
                'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                'headers':HEADERS,'records':[
                   {'_source_row':i,**dict(zip(HEADERS,values))}
                   for i,values in sorted(by_row.items()) if i>1]}


def load_bundle(path: Path) -> dict:
    if path.suffix.lower()=='.xlsx': return load_xlsx(path)
    if path.stat().st_size>25*1024*1024: raise ValueError('Input bundle exceeds 25 MiB.')
    data=json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data,dict): raise ValueError('Expected an object bundle, not an arbitrary JSON API response.')
    return data


def validate_source_bundle(bundle: dict):
    """Validate original values without opening a database or changing the input."""
    if bundle.get('headers')!=HEADERS: raise ValueError('The eight original header names must match.')
    records=bundle.get('records')
    if not isinstance(records,list) or not records: raise ValueError('No source records.')
    if len(records)>100000: raise ValueError('Batch exceeds 100,000 records; split with explicit provenance.')
    if not isinstance(bundle.get('source_name'),str) or not 1 <= len(bundle['source_name']) <= 500:
        raise ValueError('Invalid source_name.')
    if not isinstance(bundle.get('sheet_name'),str) or not 1 <= len(bundle['sheet_name']) <= 300:
        raise ValueError('Invalid sheet_name.')
    rows=[]; ids=set(); row_ids=set()
    for index,record in enumerate(records,start=2):
        if not isinstance(record,dict): raise ValueError('Every source record must be an object.')
        if set(record)-{'_source_row'}!=set(HEADERS): raise ValueError(f'Wrong fields in source row {index}.')
        data={h:record[h] for h in HEADERS}
        if any(v is not None and not isinstance(v,str) for v in data.values()):
            raise ValueError(f'Non-text source value in row {index}.')
        for required in HEADERS[:4]:
            if not data[required] or not data[required].strip(): raise ValueError(f'Empty required field: {required}.')
        row_no=record.get('_source_row',index)
        if isinstance(row_no,bool) or not isinstance(row_no,int) or row_no<2 or row_no in row_ids: raise ValueError('Invalid/duplicate source row.')
        if data['관리번호'] in ids: raise ValueError('Duplicate management IDs: explicit review required.')
        for field, maximum in [('관리번호',300),('작업 단계',300),('사고 유형',200),('위험등급',80)]:
            if data[field] is not None and len(data[field])>maximum:
                raise ValueError(f'{field} exceeds database field length; explicit schema review required.')
        ids.add(data['관리번호']); row_ids.add(row_no); rows.append((row_no,data))
    original_hash=bundle.get('sha256','')
    if not isinstance(original_hash,str): raise ValueError('Original SHA-256 must be text.')
    if not re.fullmatch('[0-9a-f]{64}',original_hash): raise ValueError('Missing original SHA-256.')
    return rows, original_hash


def ingest(db: Database, bundle: dict) -> dict:
    rows, original_hash = validate_source_bundle(bundle)
    doc_id='doc_'+original_hash[:24]
    with db.session(write=True) as c:
        acquire_operation_lock(c, 'ingest:' + original_hash)
        existing=c.execute(select(t.source_documents.c.record_count).where(t.source_documents.c.sha256 == original_hash)).fetchone()
        if existing:
            old=[(r['source_row'],json.loads(r['raw_json'])) for r in c.execute(
                'SELECT source_row,raw_json FROM source_records WHERE document_id=? ORDER BY source_row',(doc_id,))]
            if old!=sorted(rows,key=lambda x:x[0]):
                raise ValueError('Existing source hash conflicts with the supplied record payload.')
            return {'document_id':doc_id,'inserted':0,'skipped':len(rows),'raw_values_preserved':True}
        c.execute(insert(t.source_documents).values(document_id=doc_id,source_name=bundle['source_name'],
            sheet_name=bundle['sheet_name'],sha256=original_hash,imported_at=now(),record_count=len(rows)))
        # Small explicit batches: no per-row network round trip and no bulk-load
        # implicit commit. All three related sets remain in the same transaction.
        for start in range(0,len(rows),100):
            source_rows=[]; chunk_rows=[]; catalog_rows=[]
            for row_no,r in rows[start:start+100]:
                record_id='rec_'+sha(doc_id+'|'+str(row_no))[:24]
                chunk_id='chk_'+sha(record_id)[:24]
                catalog_id='cat_'+sha(record_id)[:24]
                raw=canonical(r)
                # Historical grades are preserved but are not copied into a new assessment.
                text='\n'.join(f'{h}: {r[h]}' for h in HEADERS[1:6] if r[h] not in (None,''))
                source_rows.append(dict(record_id=record_id,document_id=doc_id,source_row=row_no,
                    management_id=r['관리번호'],raw_json=raw,content_sha256=sha(raw)))
                chunk_rows.append(dict(chunk_id=chunk_id,record_id=record_id,document_id=doc_id,text=text,source_row=row_no))
                catalog_rows.append(dict(catalog_id=catalog_id,record_id=record_id,chunk_id=chunk_id,
                    work_step=r['작업 단계'],hazard=r['유해·위험요인'],accident_type=r['사고 유형'],
                    current_measures=r['현재 안전조치'],additional_measures=r['추가 위험감소 대책'],
                    original_risk_grade=r['위험등급'],original_risk_calculation=r['위험성 산정내역']))
            c.executemany(insert(t.source_records),source_rows)
            c.executemany(insert(t.document_chunks),chunk_rows)
            c.executemany(insert(t.hazard_catalog),catalog_rows)
    return {'document_id':doc_id,'inserted':len(rows),'skipped':0,'raw_values_preserved':True}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True)
    args=p.parse_args()
    db=None
    try:
        db=Database(database_url_from_env()); db.check_ready(deep=True)
        print(json.dumps(ingest(db,load_bundle(args.source)),ensure_ascii=False))
    except (SQLAlchemyError,ModuleNotFoundError) as exc:
        p.exit(2,f'Database operation failed ({type(exc).__name__}); check private configuration.\n')
    except (ValueError,KeyError,zipfile.BadZipFile,ET.ParseError,OSError,RuntimeError) as exc:
        p.exit(2,f'Ingestion rejected: {exc}\n')
    finally:
        if db is not None: db.close()
if __name__=='__main__': main()
