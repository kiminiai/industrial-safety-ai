"""Separate, explicitly initialized account/notification database. No business schema DDL."""
from contextlib import contextmanager
import hashlib
import hmac
import json
import secrets
import re
import time
from sqlalchemy import (MetaData,Table,Column,String,Integer,Text,ForeignKey,CheckConstraint,
                        UniqueConstraint,ForeignKeyConstraint,Index,create_engine,select,insert,update,inspect)
from sqlalchemy.engine import make_url
from .errors import DomainError
from .tables import BIG, OPTS

metadata=MetaData()
users=Table('service_users',metadata,Column('user_id',String(64),primary_key=True),
    Column('username',String(100),unique=True,nullable=False),Column('display_name',String(100),nullable=False),
    Column('password_hash',String(200),nullable=False),Column('role',String(10),nullable=False),
    Column('active',Integer,nullable=False),CheckConstraint("role IN ('admin','worker','developer')"))
sessions=Table('service_sessions',metadata,Column('token_hash',String(64),primary_key=True),
    Column('user_id',String(64),ForeignKey(users.c.user_id),nullable=False),
    Column('expires_at',Integer,nullable=False),Column('revoked',Integer,nullable=False))
attempts=Table('service_login_attempts',metadata,Column('account_hash',String(64),primary_key=True),
    Column('window_start',Integer,nullable=False),Column('failures',Integer,nullable=False))
notifications=Table('service_notifications',metadata,Column('sequence',Integer,primary_key=True,autoincrement=True),
    Column('notification_id',String(64),unique=True,nullable=False),
    Column('recipient_id',String(64),ForeignKey(users.c.user_id),nullable=False),
    Column('sender_id',String(64),ForeignKey(users.c.user_id),nullable=False),
    Column('assessment_id',String(120),nullable=False),Column('assessment_version',Integer,nullable=False),
    Column('message',String(500),nullable=False),Column('created_at',Integer,nullable=False),Column('read_at',Integer))
requests=Table('service_notification_requests',metadata,Column('sender_id',String(64),ForeignKey(users.c.user_id),primary_key=True),
    Column('request_key',String(100),primary_key=True),Column('request_hash',String(64),nullable=False),
    Column('response_json',Text,nullable=False))
visits=Table('service_page_visits',metadata,
    Column('user_id',String(64),ForeignKey(users.c.user_id),primary_key=True),
    Column('visit_id',String(64),primary_key=True),Column('page_id',String(80),nullable=False),
    Column('step_id',String(80),nullable=False),Column('revision',Integer,nullable=False),
    Column('elapsed_ms',Integer,nullable=False),Column('active_ms',Integer,nullable=False),
    Column('outcome',String(20),nullable=False),Column('received_at',Integer,nullable=False),
    Column('updated_at',Integer,nullable=False),Column('payload_hash',String(64),nullable=False))
Index('ix_service_page_visits_received',visits.c.received_at)
events=Table('service_step_events',metadata,
    Column('sequence',Integer,primary_key=True,autoincrement=True),
    Column('user_id',String(64),ForeignKey(users.c.user_id),nullable=False),
    Column('event_id',String(64),nullable=False),Column('session_id',String(64),nullable=False),
    Column('attempt_id',String(64),nullable=False),Column('flow_id',String(20),nullable=False),
    Column('flow_version',String(64),nullable=False),Column('ui_version',String(64),nullable=False),
    Column('step_id',String(80),nullable=False),Column('step_visit_id',String(64),nullable=False),
    Column('event_index',Integer,nullable=False),Column('event_type',String(20),nullable=False),
    Column('occurred_at',Integer,nullable=False),Column('elapsed_ms',Integer,nullable=False),
    Column('active_ms',Integer,nullable=False),Column('outcome',String(20),nullable=False),
    Column('wait_ms',Integer,nullable=False),Column('request_id',String(64)),Column('error_code',String(64)),
    Column('received_at',Integer,nullable=False),Column('payload_hash',String(64),nullable=False),
    UniqueConstraint('user_id','event_id',name='uq_step_event_delivery'),
    UniqueConstraint('user_id','attempt_id','event_index',name='uq_step_event_order'))
Index('ix_step_events_received',events.c.received_at,events.c.sequence)
Index('ix_step_events_attempt',events.c.user_id,events.c.attempt_id)
event_context=Table('service_event_context',metadata,
    Column('user_id',String(64),primary_key=True),Column('event_id',String(64),primary_key=True),
    Column('page_id',String(64)),Column('target',String(64)),
    ForeignKeyConstraint(['user_id','event_id'],['service_step_events.user_id','service_step_events.event_id']))
input_drafts=Table('service_tbm_input_drafts',metadata,
    Column('user_id',String(64),ForeignKey(users.c.user_id),primary_key=True),
    Column('draft_id',String(64),primary_key=True),Column('version',Integer,nullable=False),
    Column('input_json',Text,nullable=False),Column('created_at',Integer,nullable=False),
    Column('updated_at',Integer,nullable=False))


kpi_packets=Table('service_kpi_packets',metadata,
    Column('packet_id',String(100),primary_key=True),
    Column('user_id',String(64),ForeignKey(users.c.user_id),nullable=False),
    Column('payload_hash',String(64),nullable=False),Column('payload_json',BIG,nullable=False),
    Column('created_at',Integer,nullable=False),**OPTS)
attempt_links=Table('service_attempt_links',metadata,
    Column('user_id',String(64),ForeignKey(users.c.user_id),primary_key=True),
    Column('attempt_id',String(64),primary_key=True),
    Column('assessment_id',String(120),primary_key=True),
    Column('assessment_version',Integer,primary_key=True),
    Column('created_at',Integer,nullable=False),**OPTS)


work_items=Table('service_work_items',metadata,
    Column('kind',String(20),primary_key=True),Column('work_id',String(64),primary_key=True),
    Column('version',Integer,nullable=False),Column('payload_json',BIG,nullable=False),
    Column('assignee_user_id',String(64),ForeignKey(users.c.user_id)),Column('state',String(40),nullable=False),
    Column('request_assessment_id',String(120)),
    UniqueConstraint('kind','request_assessment_id',name='uq_work_request_assessment'),
    Column('created_by',String(64),ForeignKey(users.c.user_id),nullable=False),
    Column('updated_at',Integer,nullable=False),**OPTS)
Index('ix_work_assignment',work_items.c.kind,work_items.c.assignee_user_id,work_items.c.updated_at)
work_events=Table('service_work_events',metadata,
    Column('user_id',String(64),ForeignKey(users.c.user_id),primary_key=True),
    Column('request_key',String(100),primary_key=True),Column('request_hash',String(64),nullable=False),
    Column('kind',String(20),nullable=False),Column('work_id',String(64),nullable=False),
    Column('version',Integer,nullable=False),Column('operation',String(40),nullable=False),
    Column('received_at',Integer,nullable=False),Column('response_json',BIG,nullable=False),
    ForeignKeyConstraint(['kind','work_id'],['service_work_items.kind','service_work_items.work_id']),
    UniqueConstraint('kind','work_id','version',name='uq_work_item_revision'),**OPTS)


def password_hash(password):
    if not isinstance(password,str) or not 12<=len(password)<=256:
        raise ValueError('Password must contain 12–256 characters')
    salt=secrets.token_bytes(16)
    digest=hashlib.scrypt(password.encode(),salt=salt,n=16384,r=8,p=1,dklen=32)
    return salt.hex()+':'+digest.hex()


def password_matches(password,encoded):
    try:
        salt,digest=encoded.split(':')
        if len(salt)!=32 or len(digest)!=64:return False
        actual=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1,dklen=32)
        return hmac.compare_digest(actual,bytes.fromhex(digest))
    except (ValueError,TypeError):return False


class AccessStore:
    def __init__(self,url,*,test=False,clock=None):
        parsed=make_url(url) if isinstance(url,str) else url
        if parsed.drivername!='mysql+pymysql' and not (test and parsed.drivername=='sqlite'):
            raise ValueError('Use a dedicated MySQL access database; SQLite is test-only')
        self.engine=create_engine(parsed,pool_pre_ping=True)
        self.clock=clock or time.time
        self.dummy=password_hash('synthetic-dummy-password-only')

    def initialize(self):
        with self.engine.begin() as c:
            present=set(inspect(c).get_table_names())
            if present-set(metadata.tables):raise ValueError('Use a separate access database, not the business database')
            from .schema_validation import verify_table_shapes
            verify_table_shapes(c,metadata.tables,present,allow_partial=True)
            metadata.create_all(c)
        self.check_ready()

    def check_ready(self):
        with self.engine.connect() as c:
            if set(inspect(c).get_table_names())!=set(metadata.tables):
                raise RuntimeError('Initialize the separate access database explicitly')
            from .schema_validation import verify_table_shapes
            verify_table_shapes(c,metadata.tables,set(metadata.tables))

    def probe(self):
        with self.engine.connect() as c:c.execute(select(users.c.user_id).limit(0))

    @contextmanager
    def transaction(self):
        with self.engine.begin() as c:yield c

    @staticmethod
    def public(user):return {k:user[k] for k in ('user_id','username','display_name','role')}

    def create_user(self,username,password,display_name,role):
        if not isinstance(username,str) or not re.fullmatch(r'[A-Za-z0-9_.@-]{1,100}',username):raise ValueError('Invalid username')
        username=username.lower()
        if not isinstance(display_name,str) or not 1<=len(display_name.strip())<=100:raise ValueError('Invalid display name')
        if role not in ('admin','worker','developer'):raise ValueError('Unsupported role')
        encoded=password_hash(password)
        with self.transaction() as c:
            if c.execute(select(users.c.user_id).where(users.c.username==username)).first():
                raise DomainError('USERNAME_EXISTS','이미 등록된 사용자입니다.',409)
            row=dict(user_id='usr_'+secrets.token_hex(16),username=username,display_name=display_name,
                     role=role,active=1,password_hash=encoded)
            c.execute(insert(users).values(**row))
        return self.public(row)

    def login(self,username,password,expected_role=None):
        stamp=int(self.clock());key=hashlib.sha256(username.encode()).hexdigest()
        # Serialize failed attempts across API workers using the account row.
        from .db import insert_if_absent,Session
        with self.transaction() as c:
            insert_if_absent(Session(c),attempts,dict(account_hash=key,window_start=stamp,failures=0),['account_hash'])
            attempt=c.execute(select(attempts).where(attempts.c.account_hash==key).with_for_update()).mappings().one()
            start=attempt['window_start'];failures=attempt['failures']
            if stamp-start>=300:start=stamp;failures=0
            if failures>=5:raise DomainError('LOGIN_RATE_LIMITED','잠시 후 다시 로그인해 주세요.',429)
            row=c.execute(select(users).where(users.c.username==username)).mappings().first()
            valid=password_matches(password,row['password_hash'] if row else self.dummy)
            if not row or not valid or not row['active'] or (expected_role is not None and row['role']!=expected_role):
                c.execute(update(attempts).where(attempts.c.account_hash==key).values(window_start=start,failures=failures+1))
                failed=True
            else:
                failed=False;c.execute(update(attempts).where(attempts.c.account_hash==key).values(window_start=stamp,failures=0))
                token=secrets.token_urlsafe(32);expires=stamp+8*3600
                c.execute(insert(sessions).values(token_hash=hashlib.sha256(token.encode()).hexdigest(),
                    user_id=row['user_id'],expires_at=expires,revoked=0))
                result={'access_token':token,'token_type':'bearer','expires_at':expires,'user':self.public(row)}
        # Raise after commit: failed attempts must survive the rejected login.
        if failed:raise DomainError('LOGIN_FAILED','아이디 또는 비밀번호를 확인하세요.',401)
        return result

    def authenticate(self,authorization):
        if not isinstance(authorization,str) or not authorization.startswith('Bearer ') or len(authorization)>200:
            raise DomainError('AUTH_REQUIRED','로그인이 필요합니다.',401)
        token=authorization[7:]
        with self.engine.connect() as c:
            row=c.execute(select(users).join(sessions).where(sessions.c.token_hash==hashlib.sha256(token.encode()).hexdigest(),
                sessions.c.expires_at>int(self.clock()),sessions.c.revoked==0,users.c.active==1)).mappings().first()
        if not row:raise DomainError('AUTH_REQUIRED','로그인이 필요합니다.',401)
        return self.public(row)

    def logout(self,authorization):
        self.authenticate(authorization)
        with self.transaction() as c:c.execute(update(sessions).where(
            sessions.c.token_hash==hashlib.sha256(authorization[7:].encode()).hexdigest()).values(revoked=1))
