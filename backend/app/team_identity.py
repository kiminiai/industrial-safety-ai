"""Short-lived server-to-server assertion; no browser password or identity token."""
import hashlib
import hmac
import time
from sqlalchemy import select
from .errors import DomainError
from .access_store import users


def resolve_actor(request,store,secret=None,password_login_enabled=False,password_login_required=False):
    authorization=request.headers.get('authorization')
    if password_login_required:
        return store.authenticate(authorization)
    if secret and not (password_login_enabled and authorization is not None):
        return identify(request,store,secret)
    return store.authenticate(authorization)


def assertion(login,secret,stamp=None):
    stamp=str(int(time.time()) if stamp is None else stamp)
    login=login.casefold()
    signature=hmac.new(secret.encode(),(stamp+'\n'+login).encode(),hashlib.sha256).hexdigest()
    return {'X-Team-Identity':login,'X-Team-Time':stamp,'X-Team-Signature':signature}


def identify(request,store,secret):
    login=request.headers.get('x-team-identity','')
    stamp=request.headers.get('x-team-time','')
    signature=request.headers.get('x-team-signature','')
    try:
        valid=(secret and len(login)<=100 and abs(int(time.time())-int(stamp))<=60
               and hmac.compare_digest(assertion(login,secret,int(stamp))['X-Team-Signature'],signature))
    except (ValueError,OverflowError):valid=False
    if not valid:raise DomainError('TEAM_IDENTITY_REQUIRED','허용된 팀 테스트 주소에서 접속하세요.',401)
    with store.engine.connect() as c:
        row=c.execute(select(users).where(users.c.username==login.casefold(),users.c.active==1)).mappings().first()
    if not row:raise DomainError('TEAM_IDENTITY_REQUIRED','등록된 팀 구성원이 아닙니다.',403)
    return store.public(row)
