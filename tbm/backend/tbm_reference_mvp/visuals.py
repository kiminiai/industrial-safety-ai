"""Select only original diagrams matching the evidence-backed lesson."""
import hashlib
import json
import re
from pathlib import Path
from .intake import equipment_tags

ASSETS=Path(__file__).resolve().parents[2]/'assets'/'diagrams'

def select_visuals(snapshot):
    if not snapshot.get('lesson',{}).get('ready'):return []
    work=snapshot['input']['work_text']
    catalog={r['id']:r for r in snapshot['references']}
    tags=list(dict.fromkeys(catalog[c['reference_id']]['tag'] for c in snapshot['lesson']['cards']))
    if not any(t in ('지게차','컨베이어','크레인') for t in tags):
        if '롤테이너' in equipment_tags(work):tags=['롤테이너']
        elif '손수레' in work or '핸드카트' in work:tags=['손수레']
        elif re.search('수작업|손으로|인력',work):tags=['인력운반']
    rights=json.loads((ASSETS/'rights.json').read_text(encoding='utf-8'))
    result=[]
    mapping={'롤테이너':'rolltainer_loading','손수레':'handcart_transport','인력운반':'manual_carry','크레인':'crane_lifting','컨베이어':'conveyor_cleaning' if re.search('청소|정비|이물|보수',work) else 'conveyor_running',
             '지게차':'forklift_dispatch' if re.search('출하|상차|하역',work) else 'forklift_loading'}
    keys=[v['key'] for v in snapshot['visual_assets']] if snapshot.get('visual_assets') is not None else [mapping.get(tag) for tag in tags]
    allowed={Path(row['file']).stem for row in rights['assets']}
    for key in keys:
        if not key:continue
        if key not in allowed:raise ValueError('Unknown saved diagram')
        path=ASSETS/(key+'.png')
        # Never fetch arbitrary remote URLs while exporting a saved revision.
        entry=next(row for row in rights['assets'] if row['file']==path.name)
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        if snapshot.get('visual_assets') is not None:
            expected=next((v for v in snapshot['visual_assets'] if v['key']==key),None)
            if not expected or expected['sha256']!=digest:raise ValueError('Saved diagram version differs; regenerate the reviewed preview')
        result.append({'path':path,'key':key,'sha256':digest,
                       'rights':rights['usage'],'source':entry.get('text_source',rights['text_source']),'reference_page':entry['reference_page'],
                       'original_diagram':True,'third_party_images_used':False})
    return result
