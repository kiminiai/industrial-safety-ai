"""Read stored TBM provenance without treating a saved assessment as approved."""
from fastapi import Depends, Path, Response
from .errors import DomainError
from .tbm_repository import TBMRepository
from .tbm_schema import installed


def context(document):
    ref=document['input'].get('assessment_reference')
    return {'contract_version':'kpi-tbm-context-v1','tbm_id':document['tbm_id'],'tbm_version':document['version'],
        'assessment_reference':ref,'education_prepared':document.get('education') is not None,
        'source_reference_count':len(document['references']),
        'revision_exists_verified':True,'approval_verified':False,'training_performed_verified':False,
        'attempt_linkage_verified':False,'preparation_activity_seconds':None,
        'kpi11_approved_reuse_percent':None,
        'measurement_requirements':['explicit_attempt_and_revision_link','observed_preparation_activity',
                                    'human_condition_scoring','actual_approval_evidence_for_kpi11'],
        'notice':'저장된 준비자료 버전과 참조만 확인합니다. 준비 활동시간·실시·승인 여부는 자동 추정하지 않습니다.'}


def install_routes(api, repo, admin, enabled):
    @api.get('/admin/kpi/tbm/{tbm_id}/revisions/{version}/context')
    def read(response:Response,tbm_id:str,version:int=Path(ge=1),user=Depends(admin)):
        if not enabled:
            raise DomainError('TBM_PREPARATION_DISABLED','TBM 준비 기능이 비활성 상태입니다.',503)
        with repo.db.engine.connect() as c:
            if not installed(c):
                raise DomainError('TBM_PREPARATION_DISABLED','TBM 저장소가 준비되지 않았습니다.',503)
        document=TBMRepository(repo.db).get(tbm_id,version)
        response.headers['Cache-Control']='no-store'
        return context(document)
