import {test} from 'node:test';
import assert from 'node:assert/strict';
import {tbmProxyOptions, TEAM_TBM_ORIGIN} from '../tbm-dev-proxy.mjs';

test('TBM proxy keeps React local and forwards only to approved API origin',()=>{
  const options=tbmProxyOptions();
  assert.equal(options.target,TEAM_TBM_ORIGIN);
  assert.equal(options.followRedirects,false);
  let handler;
  options.configure({on(name,fn){assert.equal(name,'proxyReq');handler=fn;}});
  const removed=[],headers={};
  handler({removeHeader:n=>removed.push(n),setHeader:(n,v)=>headers[n]=v});
  assert.ok(removed.includes('authorization')&&removed.includes('cookie'));
  assert.ok(removed.includes('tailscale-user-login'));
  assert.equal(headers.Origin,TEAM_TBM_ORIGIN);
  assert.ok(!removed.includes('x-tbm-token'));
});
test('local TBM backend is configurable without exposing credentials to React',()=>{
  assert.equal(tbmProxyOptions('http://127.0.0.1:8040').target,'http://127.0.0.1:8040');
  for(const url of ['https://evil.example','http://localhost.evil:8040',
    TEAM_TBM_ORIGIN+'/tbm/',TEAM_TBM_ORIGIN+'?token=bad','http://user:password@127.0.0.1:8040'])
    assert.throws(()=>tbmProxyOptions(url));
});
