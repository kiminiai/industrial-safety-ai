import test from 'node:test';
import assert from 'node:assert/strict';
import {createRiskApi,assessmentUpdatePayload} from '../../clients/risk-api.mjs';
const methods=[['workspace',[],'GET','workspace'],['currentUser',[],'GET','auth/me'],
 ['adminOverview',[],'GET','admin/overview'],['listIncompleteAssessments',[],'GET','admin/assessments/incomplete'],
 ['listReminderRecipients',[],'GET','admin/users'],['listNotifications',[],'GET','notifications'],
 ['sendReminder',[{assessment_id:'a',expected_version:1,recipient_ids:['w']},'reminder-key-001'],'POST','notifications/reminders'],
 ['markNotificationRead',['ntf_1'],'PUT','notifications/ntf_1/read'],['measureReview',['a',2],'GET','assessments/a/measure-review'],
 ['sendEventBatch',[[{event_id:'test'}]],'POST','telemetry/events/batch']];
for(const [name,args,method,route] of methods)test('access client '+name,async()=>{
 const calls=[];
 const api=createRiskApi({baseUrl:'http://127.0.0.1:8000',getProjectKey:()=> 'synthetic-project-key-only-123456789',
  getAccessToken:()=> 'synthetic_session_token_123456',fetchImpl:async(url,options)=>{calls.push({url,options});return new Response('{}');}});
 await api[name](...args);
 assert.equal(calls.length,1);assert.equal(new URL(calls[0].url).pathname,'/api/v1/'+route);
 assert.equal(calls[0].options.method,method);assert.equal(calls[0].options.headers.Authorization,'Bearer synthetic_session_token_123456');
 assert.equal(new URL(calls[0].url).searchParams.has('access_token'),false);
 if(name==='sendReminder')assert.equal(calls[0].options.headers['Idempotency-Key'],'reminder-key-001');
 if(name==='listReminderRecipients')assert.equal(new URL(calls[0].url).searchParams.get('role'),'all');
});

test('recipient directory supports explicit worker filtering without forcing it for every team',async()=>{
 let requested;
 const api=createRiskApi({baseUrl:'http://127.0.0.1:8000',getProjectKey:()=> 'synthetic-project-key-only-123456789',
  fetchImpl:async(url)=>{requested=url;return new Response('{}');}});
 await api.listReminderRecipients({role:'worker',limit:1,offset:2});
 const params=new URL(requested).searchParams;
 assert.equal(params.get('role'),'worker');assert.equal(params.get('limit'),'1');assert.equal(params.get('offset'),'2');
});
test('handoff client preserves extended current controls and implementation metadata',()=>{
 const detail={version:2,tasks:[{name:'test',risk_items:[{hazard:'test',current_measures:'a',current_measure_items:['a'],
  measures:[{text:'b',implementation:{status:'in_progress',note:'keep'}}]}]}]};
 const output=assessmentUpdatePayload(detail);const risk=output.tasks[0].risk_items[0];
 assert.deepEqual(risk.current_measure_items,['a']);assert.equal(risk.measures[0].implementation.note,'keep');
 risk.measures[0].implementation.note='changed';assert.equal(detail.tasks[0].risk_items[0].measures[0].implementation.note,'keep');
});

test('login bootstraps without an existing session, subsequent logout uses the session',async()=>{
 const calls=[];let token=null;
 const api=createRiskApi({baseUrl:'http://127.0.0.1:8000',getProjectKey:()=> 'synthetic-project-key-only-123456789',
  getAccessToken:()=>token,fetchImpl:async(url,options)=>{calls.push({url,options});return new Response('{}');}});
 await api.capabilities();await api.login({username:'worker',password:'synthetic-only',role:'worker'});
 assert.equal(calls[1].options.headers.Authorization,undefined);
 assert.equal(JSON.parse(calls[1].options.body).role,'worker');
 token='synthetic_session_token_123456';await api.logout();
 assert.equal(calls[2].options.headers.Authorization,'Bearer '+token);
});
