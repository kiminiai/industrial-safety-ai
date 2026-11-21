"""Keep TBM generation diagnostics on the server, not in the mobile UI."""
import json
import logging
import uuid
from fastapi.responses import JSONResponse

logger=logging.getLogger('safemate.tbm.preview')

def preview_error_response(path,status,content):
    if path.strip('/')!='tbm/api/preview' or status not in (500,502,503,504):
        return None
    try:
        value=json.loads(content)
        detail=value.get('detail','') if isinstance(value,dict) else ''
    except (ValueError,TypeError,UnicodeError):detail=''
    error_id='TBM-'+uuid.uuid4().hex[:12]
    # Only server-side local gateway logs receive the bounded diagnostic. Never
    # log request inputs, cookies or authorization headers. Escape newlines so
    # source/model text cannot forge additional log records.
    logger.warning('preview_failure id=%s upstream_status=%s diagnostic=%s',error_id,status,
        json.dumps({'detail':str(detail)[:8000]},ensure_ascii=False))
    if status==504:
        message='교육자료 생성 시간이 초과됐습니다. 잠시 후 다시 시도해 주세요.'
        code='TBM_EDUCATION_TIMEOUT'
    elif status==503:
        message='교육자료 생성 서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.'
        code='TBM_EDUCATION_UNAVAILABLE'
    elif isinstance(detail,str) and any(term in detail for term in ('교육 내용','인용 검증','근거 연결')):
        message='교육 내용과 관련 근거를 확인하지 못해 자료를 생성할 수 없습니다.'
        code='TBM_EDUCATION_VALIDATION_FAILED'
    else:
        message='교육자료를 생성하지 못했습니다. 잠시 후 다시 시도해 주세요.'
        code='TBM_EDUCATION_FAILED'
    return JSONResponse({'detail':message+' (오류번호: '+error_id+')','error_code':code,'error_id':error_id},
        status_code=status,headers={'Cache-Control':'no-store','X-TBM-Error-ID':error_id})
