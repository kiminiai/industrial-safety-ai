from test_access_api import access,auth,PASSWORD


def test_measurement_access_is_exclusive_and_collection_stays_available(access):
    client,store,*_,tokens=access
    for role in ('admin','worker','developer'):
        headers=auth(tokens,role)
        permissions=client.get('/api/v1/workspace',headers=headers).json()['permissions']
        assert permissions['measurement_tools']==(role=='developer')
        assert permissions['manage_users']==(role=='admin')
        for path in ('/api/v1/admin/kpi/funnel?from_ts=1&to_ts=2&flow_version=x&ui_version=x',
                     '/api/v1/admin/telemetry/events?from_ts=1&to_ts=2',
                     '/api/v1/assessments/missing/revisions/1/observations'):
            response=client.get(path,headers=headers)
            assert response.status_code!=403 if role=='developer' else response.status_code==403
    assert client.get('/api/v1/admin/users',headers=auth(tokens,'developer')).status_code==403
    assert client.post('/api/v1/auth/login',json={'username':'developer','password':PASSWORD,'role':'developer'}).status_code==200
