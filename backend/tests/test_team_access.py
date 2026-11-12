import io
import json
import socket
import ssl
from urllib.error import HTTPError,URLError
import pytest
from scripts.check_team_access import diagnose,main

URL='https://synthetic.tail-test.ts.net'
def resolver(*args,**kwargs):return [(1,2,3,'',('100.64.0.1',443))]
def ready(request,timeout):
    assert request.full_url==URL+'/ready'
    assert not request.has_header('X-project-key')
    return io.BytesIO(b'{"status":"ready"}')

def test_read_only_connection_does_not_claim_browser_flow():
    result=diagnose(URL,resolver=resolver,opener=ready)
    assert result['ready'] and not result['browser_workflow_tested']
    assert not result['database_writes_requested']

def test_dns_failure_never_attempts_http():
    def failed(*args,**kwargs):raise socket.gaierror('private-dns-message')
    def forbidden(*args,**kwargs):pytest.fail('Must not use HTTP when DNS failed')
    result=diagnose(URL,resolver=failed,opener=forbidden)
    assert result['code']=='DNS_LOOKUP_FAILED' and 'private' not in str(result)

@pytest.mark.parametrize('status,code',[(401,'AUTH_REQUIRED'),(403,'TEAM_ACCESS_DENIED'),(502,'API_UNAVAILABLE'),(503,'SERVER_NOT_READY'),(302,'HTTP_ERROR')])
def test_http_failures_are_distinct_and_redacted(status,code):
    def fail(*args,**kwargs):raise HTTPError(URL,status,'private-server-message',{},None)
    result=diagnose(URL,resolver=resolver,opener=fail)
    assert result['code']==code and 'private' not in str(result)

@pytest.mark.parametrize('error,code',[(ssl.SSLCertVerificationError('private-cert'),'TLS_VERIFICATION_FAILED'),(TimeoutError('private-timeout'),'CONNECTION_FAILED')])
def test_transport_failure_is_redacted(error,code):
    def fail(*args,**kwargs):raise URLError(error)
    result=diagnose(URL,resolver=resolver,opener=fail)
    assert result['code']==code and 'private' not in str(result)

@pytest.mark.parametrize('payload',[b'not-json',b'[]',b'{"status":"loading"}',b'x'*4097])
def test_invalid_and_loading_response_not_success(payload):
    assert not diagnose(URL,resolver=resolver,opener=lambda *a,**k:io.BytesIO(payload))['ready']

@pytest.mark.parametrize('url',['http://synthetic.ts.net','https://example.com','https://user:secret@synthetic.ts.net','https://synthetic.ts.net/?token=secret','https://synthetic.ts.net/api'])
def test_invalid_target_rejected_before_network(url):
    with pytest.raises(ValueError):diagnose(url)

def test_cli_invalid_input_never_echoes_private_url(capsys):
    assert main(['--url','https://user:secret@example.com'])==2
    result=capsys.readouterr().out
    assert json.loads(result)['code']=='INVALID_URL' and 'secret' not in result
