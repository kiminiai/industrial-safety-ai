"""Strict JSON envelope normalization; never repair candidate text or citations."""
from app.models import GeneratedDraft

def normalize_content(content, allowed_ids):
    if not isinstance(content,str) or len(content)>100000:
        raise ValueError('Model output must be bounded text.')
    text=content.strip()
    # Accept only an entire JSON code block, not explanatory prose or fragments.
    if text.startswith('```json\n') and text.endswith('\n```'):
        text=text[8:-4].strip()
    result=GeneratedDraft.model_validate_json(text)
    if any(cid not in allowed_ids for item in result.candidates for cid in item.citation_chunk_ids):
        raise ValueError('Model cited an unselected source.')
    return result.model_dump_json()
