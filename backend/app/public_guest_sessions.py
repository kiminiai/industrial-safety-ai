"""Per-browser public workspaces backed by real service accounts and records."""
import hashlib
import json
import re
import secrets
import sqlite3
import time
from pathlib import Path

class GuestSessions:
    def __init__(self, path, factory):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True);self.factory=factory
        with self.db() as c:
            c.executescript('CREATE TABLE IF NOT EXISTS sessions (key TEXT PRIMARY KEY, user TEXT NOT NULL, expires REAL NOT NULL);'
                'CREATE TABLE IF NOT EXISTS resources (session TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL, PRIMARY KEY(session,kind,id));')

    def db(self): return sqlite3.connect(self.path,timeout=20)
    def key(self, token): return hashlib.sha256(token.encode()).hexdigest()
    def user(self, token):
        if not token or len(token)>200:return None
        with self.db() as c:r=c.execute('SELECT user FROM sessions WHERE key=? AND expires>?',(self.key(token),time.time())).fetchone()
        return json.loads(r[0]) if r else None

    def create(self):
        with self.db() as c:
            if c.execute('SELECT count(*) FROM sessions WHERE expires>?',(time.time()-3600,)).fetchone()[0]>=1000:
                raise RuntimeError('Public session capacity reached')
        value=self.factory()
        with self.db() as c:c.execute('INSERT INTO sessions VALUES(?,?,?)',(self.key(value['access_token']),json.dumps(value['user']),time.time()+28800))
        return value

    def own(self,token,kind,identifier):
        if not isinstance(identifier,str):return False
        with self.db() as c:return c.execute('SELECT 1 FROM resources WHERE session=? AND kind=? AND id=?',(self.key(token),kind,identifier)).fetchone() is not None

    def ids(self,token,kind):
        with self.db() as c:return [r[0] for r in c.execute('SELECT id FROM resources WHERE session=? AND kind=? ORDER BY rowid DESC',(self.key(token),kind))]

    def record(self,token,payload):
        mapping={'site_id':'sites','assessment_id':'assessments','run_id':'drafts','tbm_id':'tbm-documents','preview_id':'tbm-previews','turn_id':'tbm-turns','context_id':'tbm-turns','chunk_id':'chunks','citation_chunk_id':'chunks'}
        def walk(value):
            if isinstance(value,dict):
                for k,v in value.items():
                    if k in mapping and isinstance(v,str):
                        with self.db() as c:c.execute('INSERT OR IGNORE INTO resources VALUES(?,?,?)',(self.key(token),mapping[k],v))
                    walk(v)
            elif isinstance(value,list):
                for v in value:walk(v)
        walk(payload)

    def permitted(self,token,path,method,payload=None):
        # Fixed allowlist: no admin, user listing, bulk corpus or other guest data.
        if path.startswith('api/v1/'):
            route=path[7:]
            allowed=(route in ('auth/me','auth/logout','workspace','capabilities','sites','assessments','drafts','assessment-checks',
                'search','search/clarify','search/refine','search/candidates','search/risk-candidates','notifications','notifications/events',
                'telemetry/events/batch','telemetry/attempt-links','telemetry/review-links')
                or re.fullmatch(r'(sites|assessments|drafts)/[A-Za-z0-9_.:-]+(?:/(?:export\.(?:xlsx|csv)|checks|revisions(?:/[0-9]+)?|history|measure-review|review(?:\.csv)?|source-measures|assessment-preview))?',route)
                or re.fullmatch(r'sources/chunks/[A-Za-z0-9_.:-]+',route))
            if not allowed:return False
            parts=route.split('/')
            if parts[0] in ('sites','assessments','drafts') and len(parts)>1 and not self.own(token,parts[0],parts[1]):return False
            if route.startswith('sources/chunks/') and not self.own(token,'chunks',parts[-1]):return False
        elif path.startswith('tbm/api/'):
            route=path[8:]
            if not (route in ('status','search','preview','documents','intake','conditions','source-catalog') or
                    re.fullmatch(r'documents/[A-Za-z0-9_.:-]+(?:/(?:export\.pptx|measurement-context|archive|restore))?',route) or
                    re.fullmatch(r'visuals/[a-z_]+\.png',route)):return False
            parts=route.split('/')
            if parts[0]=='documents' and len(parts)>1 and not self.own(token,'tbm-documents',parts[1]):return False
        else:return False
        mapping={'site_id':'sites','assessment_id':'assessments','origin_run_id':'drafts','run_id':'drafts',
                 'document_id':'tbm-documents','tbm_id':'tbm-documents','preview_id':'tbm-previews','turn_id':'tbm-turns','context_id':'tbm-turns'}
        def owned(value):
            if isinstance(value,dict):
                for k,v in value.items():
                    if k in mapping and v and not self.own(token,mapping[k],v):return False
                    if k=='chunk_ids' and isinstance(v,list) and any(not self.own(token,'chunks',cid) for cid in v):return False
                    if not owned(v):return False
            elif isinstance(value,list):return all(owned(v) for v in value)
            return True
        return owned(payload)


def account_factory(store):
    def create():
        name='qr_guest_'+secrets.token_hex(12)
        password=secrets.token_urlsafe(40)
        store.create_user(name,password,'QR 방문자','worker')
        return store.login(name,password,'worker')
    return create
