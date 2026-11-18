"""Verified local API snapshot discovery; never a generation evidence corpus."""
import hashlib
import json
import os
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl

SOURCE = 'https://www.data.go.kr/data/15139398/openapi.do'


@lru_cache(maxsize=4)
def load_catalog(receipt_path):
    receipt = Path(receipt_path).resolve(strict=True)
    root = receipt.parent
    data = json.loads(receipt.read_text(encoding='utf-8-sig'))
    if data.get('status') != 'complete' or data.get('source_id') != 'kosha-media-links-15139398':
        raise ValueError('Complete KOSHA media receipt required')
    rows = []; seen = set(); rejected = 0
    pages = data['pages']
    if [p['page'] for p in pages] != list(range(1, len(pages)+1)):
        raise ValueError('Noncontiguous pages')
    for page in pages:
        name = page['manifest_filename']
        if Path(name).name != name:
            raise ValueError('Invalid manifest name')
        manifest = json.loads((root/name).read_text(encoding='utf-8-sig'))
        digest = page['raw_sha256']
        if not re.fullmatch('[0-9a-f]{64}', digest) or manifest['raw_sha256'] != digest:
            raise ValueError('Invalid raw digest')
        raw = (root/(digest+'.bin')).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError('Raw digest mismatch')
        payload = json.loads(raw)
        if str(payload['header']['resultCode']) != '00':
            raise ValueError('Unsuccessful page')
        items = payload['body']['items']['item']
        if len(items) != page['records'] or payload['body']['totalCount'] != data['records']:
            raise ValueError('Count mismatch')
        for item in items:
            identity = hashlib.sha256(json.dumps(item,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            if identity in seen:
                raise ValueError('Duplicate source record')
            seen.add(identity)
            title = str(item.get('MED_SJ_NM') or '').strip()
            url = str(item.get('MED_URL') or '').strip()
            parsed = urlsplit(url)
            unsafe = any(re.search('key|token|password|secret|signature', k, re.I) for k,v in parse_qsl(parsed.query))
            if not title or not parsed.hostname or parsed.scheme not in ('http','https') or parsed.username or parsed.password or unsafe:
                rejected += 1
                continue
            rows.append({'reference_id':'KOSHA-MEDIA-'+identity, 'title':title,
                         'url':url,'published_date_raw':str(item.get('MED_COMPY_DY') or ''),
                         'source_url':SOURCE,'raw_sha256':digest,'approved':False,
                         'automatic_adoption_allowed':False,'content_kind':'public_media_link',
                         'condition_alignment':'needs_review'})
    if len(seen) != data['records']:
        raise ValueError('Incomplete snapshot')
    return rows, {'source_records':len(seen),'searchable_records':len(rows),
                  'rejected_records':rejected,'unique_urls':len({r['url'] for r in rows}),
                  'missing_dates':sum(not r['published_date_raw'] for r in rows)}


def discover(query):
    result = {'state':'not_configured','items':[], 'source_url':SOURCE,
              'matching_method':'literal_title_tokens','quality_validated':False,
              'generation_ready':False,'notice':'자료명 일치 링크입니다. 원문·현장 적합성·이용조건을 별도 확인하세요.'}
    path = os.environ.get('PUBLIC_MEDIA_RECEIPT_PATH')
    if not path:
        return result
    try:
        rows, audit = load_catalog(path)
    except (OSError, ValueError, KeyError, TypeError):
        result['state'] = 'snapshot_unavailable'
        return result
    tokens = set(re.findall(r'[가-힣A-Za-z0-9]{2,}', query.lower()))
    matches = [(sum(token in row['title'].lower() for token in tokens),row) for row in rows]
    matches = sorted((pair for pair in matches if pair[0]),key=lambda pair:(-pair[0],pair[1]['reference_id']))
    result.update(state='matched' if matches else 'no_title_match',audit=audit,
                  matched_records=len(matches),items=[dict(row,matched_title_tokens=count) for count,row in matches[:5]])
    return result
