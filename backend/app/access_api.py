"""Backend-only login, administrator reminders and private in-app notification delivery."""
import asyncio
import hashlib
import json
import re
import secrets
from typing import Literal
import anyio
from fastapi import Depends,Header,Query,Request,Response
from fastapi.responses import StreamingResponse
from pydantic import Field,ConfigDict
from sqlalchemy import select,insert,update,func
from .models import StrictModel
from .errors import DomainError
from . import tables as business
from .access_store import users,sessions,notifications,requests
from .service_permissions import service_admin, assessment_export


class Login(StrictModel):
    model_config=ConfigDict(str_strip_whitespace=False)
    username:str=Field(min_length=1,max_length=100,pattern=r'^[A-Za-z0-9_.@-]+$')
    password:str=Field(min_length=1,max_length=256)
    role:Literal['admin','worker','developer']|None=None


class NewUser(Login):
    password:str=Field(min_length=12,max_length=256)
    display_name:str=Field(min_length=1,max_length=100,pattern=r'\S')
    role:Literal['admin','worker']='worker'


class Reminder(StrictModel):
    assessment_id:str=Field(min_length=1,max_length=120)
    expected_version:int=Field(ge=1)
    recipient_ids:list[str]=Field(min_length=1,max_length=100)


class UserAccessUpdate(StrictModel):
    role:Literal['admin','worker']
    active:bool=Field(strict=True)
    expected_role:Literal['admin','worker']
    expected_active:bool=Field(strict=True)


def install_access_routes(api,repo,store,*,team_identity_secret=None,password_login_enabled=False,
                          password_login_required=False,enforce_user_auth=False,tbm_preparation_enabled=False):
    def available():
        if store is None:raise DomainError('AUTH_NOT_CONFIGURED','사용자 인증 API가 설정되지 않았습니다.',503)
        return store

    def actor(request:Request,authorization:str|None=Header(None)):
        from .team_identity import resolve_actor
        return resolve_actor(request,available(),team_identity_secret,password_login_enabled,password_login_required)

    def admin(user=Depends(actor)):
        if not service_admin(user):raise DomainError('FORBIDDEN','관리자 권한이 필요합니다.',403)
        return user

    def developer(user=Depends(actor)):
        if user['role']!='developer':raise DomainError('FORBIDDEN','개발자 전용 측정 기능입니다.',403)
        return user

    def private(response):response.headers['Cache-Control']='no-store'
    from .visit_api import install_visit_routes
    install_visit_routes(api,available,actor,developer)
    from .step_events import install_step_event_routes
    install_step_event_routes(api,available,actor,developer)
    from .kpi_measurement import install_routes as install_kpi
    install_kpi(api,developer)
    from .kpi_storage import install_routes as install_kpi_storage
    install_kpi_storage(api,available,actor,developer,repo)
    from .kpi_funnel import install_routes as install_kpi_funnel
    install_kpi_funnel(api,available,developer)
    from .kpi_compare import install_routes as install_kpi_compare
    install_kpi_compare(api,available,developer)
    from .kpi_tbm_context import install_routes as install_kpi_tbm_context
    install_kpi_tbm_context(api,repo,developer,tbm_preparation_enabled)
    from .tbm_approval_context import install_routes as install_tbm_approval_context
    install_tbm_approval_context(api,available,developer,repo,tbm_preparation_enabled)
    from .assessment_input_review import install_routes as install_input_review
    install_input_review(api,repo,admin)
    from .workflow_api import install_routes as install_workflow
    install_workflow(api,available,actor,admin,repo)
    from .review_activity import install_routes as install_review_activity
    install_review_activity(api,available,admin)
    from .workflow_trace import install_routes as install_workflow_trace
    install_workflow_trace(api,available,admin,repo)
    from .action_workflow import install_routes as install_actions
    install_actions(api,available,actor,admin)
    from .tbm_delivery import install_routes as install_delivery
    install_delivery(api,available,actor,admin,repo,tbm_preparation_enabled)
    from .assessment_reports import install_routes as install_reports
    install_reports(api,available,admin,repo)
    from .tbm_input_drafts import install_input_drafts
    install_input_drafts(api,available,actor)

    @api.post('/auth/login')
    def login(data:Login,response:Response):
        if team_identity_secret and not password_login_enabled:raise DomainError('PASSWORD_LOGIN_DISABLED','별도 로그인은 사용하지 않습니다.',404)
        private(response);return available().login(data.username.lower(),data.password,data.role)

    @api.get('/auth/me')
    def me(response:Response,user=Depends(actor)):
        private(response);return user

    @api.get('/workspace')
    def workspace(response:Response,user=Depends(actor)):
        """Role-aware entry contract; authorization remains on every protected route."""
        private(response)
        return {'contract':'workspace-v1','user':user,
                'permissions':{'assessment_export':not enforce_user_auth or assessment_export(user),
                    'admin_overview':service_admin(user),'manage_users':service_admin(user),
                    'send_reminders':service_admin(user),'telemetry_export':user['role']=='developer',
                    'measurement_tools':user['role']=='developer'},
                'permissions_scope':'role_authorization_only_check_capabilities_for_features',
                'administrator':{'available':service_admin(user),'overview_url':'/api/v1/admin/overview' if service_admin(user) else None},
                'notifications':{'inbox_url':'/api/v1/notifications','events_url':'/api/v1/notifications/events',
                                 'recipient_directory_url':'/api/v1/admin/users?role=all' if service_admin(user) else None,
                                 'delivery':'in_app_and_sse','external_push':False}}

    @api.get('/admin/overview')
    def overview(response:Response,user=Depends(admin)):
        with repo.db.session() as c:
            counts={row['document_state']:row['document_count'] for row in c.execute(
                select(business.assessments.c.document_state,func.count().label('document_count'))
                .group_by(business.assessments.c.document_state))}
        with available().engine.connect() as c:
            workers=c.execute(select(func.count()).select_from(users).where(users.c.role=='worker',users.c.active==1)).scalar()
        private(response)
        return {'contract':'admin-overview-v1','assessment_counts':{'draft':counts.get('draft',0),'saved':counts.get('saved',0)},
                'active_worker_count':workers,'incomplete_url':'/api/v1/admin/assessments/incomplete',
                'state_meaning':'document_state_only_not_safety_or_approval','cross_database_snapshot':False}

    @api.post('/auth/logout')
    def logout(request:Request,response:Response,user=Depends(actor)):
        if team_identity_secret and not password_login_enabled:raise DomainError('PASSWORD_LOGIN_DISABLED','Tailscale 접속을 사용합니다.',404)
        available().logout(request.headers.get('authorization'));private(response);return {'logged_out':True}

    @api.post('/admin/users',status_code=201)
    def create_user(data:NewUser,response:Response,user=Depends(admin)):
        if team_identity_secret and not password_login_enabled:raise DomainError('PASSWORD_LOGIN_DISABLED','팀 구성원은 서버에서 설정합니다.',404)
        private(response);return available().create_user(data.username.lower(),data.password,data.display_name,data.role)

    @api.get('/admin/users')
    def recipients(response:Response,user=Depends(admin),role:Literal['admin','worker','all']='worker',
                   limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0,le=100000)):
        with available().engine.connect() as c:
            filters=[users.c.active==1]
            if role!='all':filters.append(users.c.role==role)
            rows=c.execute(select(users).where(*filters)
                .order_by(users.c.username).limit(limit).offset(offset)).mappings()
            result=[available().public(row) for row in rows]
            total=c.execute(select(func.count()).select_from(users).where(*filters)).scalar()
        private(response);return {'items':result,'total':total,'limit':limit,'offset':offset}

    @api.put('/admin/users/{user_id}')
    def change_access(user_id:str,data:UserAccessUpdate,response:Response,user=Depends(admin)):
        with available().transaction() as c:
            admins=list(c.execute(select(users.c.user_id).where(users.c.role=='admin',users.c.active==1)
                .order_by(users.c.user_id).with_for_update()).scalars())
            row=c.execute(select(users).where(users.c.user_id==user_id).with_for_update()).mappings().first()
            if not row:raise DomainError('NOT_FOUND','사용자를 찾지 못했습니다.',404)
            if row['role']!=data.expected_role or bool(row['active'])!=data.expected_active:
                raise DomainError('VERSION_CONFLICT','현재 사용자 권한을 다시 확인하세요.',409)
            if row['role']=='admin' and row['active'] and (data.role!='admin' or not data.active) and len(admins)<=1:
                raise DomainError('LAST_ADMIN_REQUIRED','최소 한 명의 활성 관리자가 필요합니다.',409)
            c.execute(update(users).where(users.c.user_id==user_id).values(role=data.role,active=int(data.active)))
            if row['role']!=data.role or bool(row['active'])!=data.active:
                c.execute(update(sessions).where(sessions.c.user_id==user_id).values(revoked=1))
        private(response);return {**available().public({**row,'role':data.role}),'active':data.active}

    @api.get('/admin/assessments/incomplete')
    def incomplete(response:Response,user=Depends(admin),limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0,le=100000)):
        with repo.db.session() as c:
            total=c.execute(select(func.count()).select_from(business.assessments).where(business.assessments.c.document_state=='draft')).scalar()
            rows=c.execute(select(business.assessments).where(business.assessments.c.document_state=='draft')
                .order_by(business.assessments.c.updated_at,business.assessments.c.assessment_id).limit(limit).offset(offset))
            result=[dict(row) for row in rows]
        private(response);return {'items':result,'total':total,'limit':limit,'offset':offset,
                                 'state_meaning':'draft_only_not_safety_or_approval'}

    @api.post('/notifications/reminders',status_code=201)
    def remind(data:Reminder,response:Response,user=Depends(admin),key:str|None=Header(None,alias='Idempotency-Key')):
        if not key or not re.fullmatch(r'[A-Za-z0-9_.:-]{8,100}',key):
            raise DomainError('IDEMPOTENCY_KEY_REQUIRED','8~100자의 요청 키가 필요합니다.',422)
        ids=sorted(set(data.recipient_ids))
        if len(ids)!=len(data.recipient_ids):raise DomainError('INVALID_RECIPIENT','중복 수신자를 제거해 주세요.',422)
        digest=hashlib.sha256(json.dumps(data.model_dump(),sort_keys=True).encode()).hexdigest()
        current=available()
        with current.transaction() as c:
            # Lock sender before checking key: concurrent retries cannot fan out twice.
            c.execute(select(users.c.user_id).where(users.c.user_id==user['user_id']).with_for_update()).one()
            previous=c.execute(select(requests).where(requests.c.sender_id==user['user_id'],requests.c.request_key==key)).mappings().first()
            if previous:
                if previous['request_hash']!=digest:raise DomainError('IDEMPOTENCY_CONFLICT','다른 내용으로 요청 키가 재사용됐습니다.',409)
                private(response);return json.loads(previous['response_json'])
            targets=list(c.execute(select(users.c.user_id).where(users.c.user_id.in_(ids),users.c.active==1)).scalars())
            if set(targets)!=set(ids):raise DomainError('INVALID_RECIPIENT','활성 팀 구성원을 지정해 주세요.',422)
            with repo.db.session() as core:
                document=core.execute(select(business.assessments).where(business.assessments.c.assessment_id==data.assessment_id).with_for_update()).fetchone()
                if document is None:raise DomainError('NOT_FOUND','평가표를 찾지 못했습니다.',404)
                if document['version']!=data.expected_version:raise DomainError('VERSION_CONFLICT','최신 평가표 버전을 확인하세요.',409)
                if document['document_state']!='draft':raise DomainError('REMINDER_NOT_NEEDED','작성중 평가표에만 작성 요청 알림을 보낼 수 있습니다.',409)
                stamp=int(current.clock());created=[]
                for recipient in ids:
                    nid='ntf_'+secrets.token_hex(16);created.append(nid)
                    c.execute(insert(notifications).values(notification_id=nid,recipient_id=recipient,sender_id=user['user_id'],
                        assessment_id=data.assessment_id,assessment_version=document['version'],
                        message='"'+document['title']+'" 위험성평가표를 작성해 주세요.',created_at=stamp))
                result={'notification_ids':created,'delivery':'in_app','external_push_sent':False,'assessment_modified':False}
                c.execute(insert(requests).values(sender_id=user['user_id'],request_key=key,request_hash=digest,response_json=json.dumps(result)))
        private(response);return result

    @api.get('/notifications')
    def inbox(response:Response,user=Depends(actor),unread_only:bool=False,limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0,le=100000)):
        query=select(notifications).where(notifications.c.recipient_id==user['user_id'])
        if unread_only:query=query.where(notifications.c.read_at.is_(None))
        with available().engine.connect() as c:
            total=c.execute(select(func.count()).select_from(query.subquery())).scalar()
            rows=[dict(row) for row in c.execute(query.order_by(notifications.c.sequence.desc()).limit(limit).offset(offset)).mappings()]
            count=c.execute(select(func.count()).select_from(notifications).where(
                notifications.c.recipient_id==user['user_id'],notifications.c.read_at.is_(None))).scalar()
        private(response);return {'items':rows,'unread_count':count,'total':total,'limit':limit,'offset':offset}

    @api.put('/notifications/{notification_id}/read')
    def read_notification(notification_id:str,response:Response,user=Depends(actor)):
        with available().transaction() as c:
            row=c.execute(select(notifications).where(notifications.c.notification_id==notification_id,
                notifications.c.recipient_id==user['user_id']).with_for_update()).mappings().first()
            if not row:raise DomainError('NOT_FOUND','알림을 찾지 못했습니다.',404)
            read_at=row['read_at'] or int(available().clock())
            c.execute(update(notifications).where(notifications.c.notification_id==notification_id).values(read_at=read_at))
        private(response);return {'notification_id':notification_id,'read_at':read_at}

    @api.get('/notifications/events')
    async def events(request:Request,user=Depends(actor),after:int=Query(0,ge=0),once:bool=False,
                     last_event_id:str|None=Header(None,alias='Last-Event-ID')):
        """SSE server delivery; browser/OS push UI is a separate frontend integration."""
        if last_event_id is not None:
            if not re.fullmatch(r'[0-9]{1,18}',last_event_id):
                raise DomainError('INVALID_EVENT_CURSOR','알림 재연결 번호를 확인해 주세요.',422)
            after=max(after,int(last_event_id))
        def poll(cursor):
            current=available()
            # The gateway assertion authenticates stream establishment; ongoing access
            # checks use the stored active user, not the expiring assertion timestamp.
            if team_identity_secret and not (password_login_enabled and request.headers.get('authorization') is not None):
                with current.engine.connect() as c:
                    active=c.execute(select(users.c.active).where(users.c.user_id==user['user_id'])).scalar()
                if active!=1:raise DomainError('AUTH_REQUIRED','접속 권한이 변경됐습니다.',401)
            else:current.authenticate(request.headers.get('authorization'))
            with current.engine.connect() as c:return [dict(row) for row in c.execute(select(notifications).where(
                notifications.c.recipient_id==user['user_id'],notifications.c.sequence>cursor)
                .order_by(notifications.c.sequence).limit(100)).mappings()]
        async def stream():
            cursor=after
            while True:
                if await request.is_disconnected():return
                try:rows=await anyio.to_thread.run_sync(poll,cursor)
                except DomainError:
                    yield 'event: auth_expired\ndata: {}\n\n';return
                for row in rows:
                    cursor=row['sequence'];yield f'id: {cursor}\nevent: notification\ndata: '+json.dumps(row,ensure_ascii=False)+'\n\n'
                if once:return
                if not rows:yield ': heartbeat\n\n'
                await asyncio.sleep(2)
        return StreamingResponse(stream(),media_type='text/event-stream',headers={'Cache-Control':'no-store','X-Accel-Buffering':'no'})
