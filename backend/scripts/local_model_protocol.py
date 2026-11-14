"""Strict JSON envelope normalization; never repair candidate text or citations."""
from app.models import GeneratedDraft
from app.tbm_assistant import Suggestions, LABELS, DATE_LABELS
from app.tbm_adaptation import FormatPlan


def generation_context(context):
    if not isinstance(context, dict):
        raise ValueError('Expected structured input.')
    if 'reference_passages' in context:
        ids = {item['chunk_id'] for item in context['reference_passages']}
        if not ids or not all(isinstance(cid, str) and cid for cid in ids):
            raise ValueError('Missing selected evidence.')
        return 'draft', ids
    message = context.get('message')
    instruction = context.get('format_request')
    if set(context) == {'format_request'} and isinstance(instruction, str) and 0 < len(instruction.strip()) <= 1000:
        return 'tbm_format', instruction
    if context.get('field_labels') in (LABELS, DATE_LABELS) and isinstance(message, str) and 0 < len(message.strip()) <= 2000:
        return 'tbm', message
    raise ValueError('Unsupported model input.')


def normalize_suggestions(content, message):
    if not isinstance(content, str) or len(content) > 100000:
        raise ValueError('Model output must be bounded text.')
    text = content.strip()
    if text.startswith('```json\n') and text.endswith('\n```'):
        text = text[8:-4].strip()
    result = Suggestions.model_validate_json(text)
    if any(item.quote not in message for item in result.proposals):
        raise ValueError('Suggestion must quote the message.')
    return result.model_dump_json()


def normalize_format(content):
    text = content.strip()
    if text.startswith('```json\n') and text.endswith('\n```'):
        text = text[8:-4].strip()
    return FormatPlan.model_validate_json(text).model_dump_json()

def normalize_content(content, allowed_ids):
    if not isinstance(content,str) or len(content)>100000:
        raise ValueError('Model output must be bounded text.')
    text=content.strip()
    # Accept only an entire JSON code block, not explanatory prose or fragments.
    if text.startswith('```json\n') and text.endswith('\n```'):
        text=text[8:-4].strip()
    import json
    raw=json.loads(text)
    if isinstance(raw,dict) and isinstance(raw.get('candidates'),list):
        if any(not isinstance(item,dict) or 'proposed_reduction_measures' not in item
               for item in raw['candidates']):
            raise ValueError('Model must explicitly return proposed measures, including an empty list when unsupported.')
    result=GeneratedDraft.model_validate_json(text)
    if any(cid not in allowed_ids for item in result.candidates for cid in item.citation_chunk_ids):
        raise ValueError('Model cited an unselected source.')
    return result.model_dump_json()
