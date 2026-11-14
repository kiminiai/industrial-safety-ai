"""Install TBM preparation routes ONLY on the existing project-key router."""
from fastapi import Depends, Query, Response, Path
from .errors import DomainError
from .tbm_models import PreparationInput, PreparationUpdate, PreparationDocument
from .tbm_repository import TBMRepository


def install_tbm_routes(api, repo, *, enabled, idempotency_dependency, pptx_enabled=False, media_catalog=None):
    tbm = TBMRepository(repo.db)

    def require_enabled(response: Response):
        response.headers['Cache-Control'] = 'no-store'
        if not enabled:
            raise DomainError('TBM_PREPARATION_DISABLED',
                'TBM 준비 기능은 스키마 초기화와 기능 활성화 후 사용할 수 있습니다.', 503)

    dependencies = [Depends(require_enabled)]

    @api.post('/tbm/preparations', status_code=201, response_model=PreparationDocument, dependencies=dependencies)
    def create_preparation(data: PreparationInput, key: str = Depends(idempotency_dependency)):
        return tbm.save(data, key)

    @api.get('/tbm/preparations', dependencies=dependencies)
    def list_preparations(site_id: str | None = Query(None, min_length=1, max_length=120),
                          date_from: str | None = Query(None, max_length=10),
                          date_to: str | None = Query(None, max_length=10),
                          limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=100000)):
        return tbm.list(site_id=site_id, date_from=date_from, date_to=date_to, limit=limit, offset=offset)

    @api.get('/tbm/preparations/{tbm_id}', response_model=PreparationDocument, dependencies=dependencies)
    def preparation(tbm_id: str):
        return tbm.get(tbm_id)

    @api.put('/tbm/preparations/{tbm_id}', response_model=PreparationDocument, dependencies=dependencies)
    def update_preparation(tbm_id: str, data: PreparationUpdate, key: str = Depends(idempotency_dependency)):
        return tbm.save(data, key, tbm_id)

    @api.get('/tbm/preparations/{tbm_id}/revisions', dependencies=dependencies)
    def history(tbm_id: str):
        return tbm.history(tbm_id)

    @api.get('/tbm/preparations/{tbm_id}/revisions/{version}', response_model=PreparationDocument, dependencies=dependencies)
    def revision(tbm_id: str, version: int = Path(ge=1, le=2147483647)):
        return tbm.get(tbm_id, version)

    @api.get('/tbm/preparations/{tbm_id}/reference-status', dependencies=dependencies)
    def reference_status(tbm_id: str):
        return tbm.reference_status(tbm_id)
    from .tbm_education import install_education_routes
    install_education_routes(api, tbm, dependencies, idempotency_dependency)
    from .tbm_media import install_media, MediaCatalog
    install_media(api, tbm, media_catalog or MediaCatalog(), dependencies, idempotency_dependency)

    @api.get('/tbm/preparations/{tbm_id}/education.pptx', dependencies=dependencies)
    def export_education(tbm_id: str, version: int = Query(ge=1, le=2147483647)):
        if not pptx_enabled:
            raise DomainError('TBM_PPTX_DISABLED', 'PPTX 출력을 활성화한 뒤 사용할 수 있습니다.', 503)
        from .tbm_export import build_tbm_pptx, MIME_TYPE, TEMPLATE_VERSION
        document = tbm.get(tbm_id, version)
        result = build_tbm_pptx(document)
        return Response(content=result, media_type=MIME_TYPE, headers={
            'Content-Disposition':f'attachment; filename="tbm-education-v{version}.pptx"',
            'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff',
            'X-TBM-Template':TEMPLATE_VERSION, 'X-TBM-Version':str(version)})
    return tbm
