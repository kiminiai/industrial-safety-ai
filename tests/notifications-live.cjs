const {chromium,expect}=require('@playwright/test');
const fs=require('node:fs/promises'),path=require('node:path'),{randomUUID}=require('node:crypto');
(async()=>{
 const base=process.argv[2],out=path.resolve(process.argv[3]);await fs.mkdir(out,{recursive:true});
 const {accounts}=JSON.parse(await fs.readFile(process.env.SAFEMATE_LOGIN_ACCOUNTS,'utf8'));
 const originals=JSON.parse(await fs.readFile(process.env.SAFEMATE_BASE_LOGIN_ACCOUNTS,'utf8')).accounts;
 const admin=accounts.find(a=>a.role==='admin'),worker=accounts.find(a=>a.role==='worker'),other=originals.find(a=>a.role==='worker');
 const browser=await chromium.launch({channel:'chrome',headless:true});const report={completed:false,only_verification_recipient:true,real_api:true};const pages=[];
 async function login(account){const context=await browser.newContext({viewport:{width:1280,height:900}});await context.addInitScript(()=>localStorage.setItem('notifications','legacy-invalid-test-value'));const page=await context.newPage();page.setDefaultTimeout(25000);pages.push(page);await page.goto(base+'/?measurement=verification');await page.getByPlaceholder('아이디로 입력하세요').fill(account.username);await page.getByPlaceholder('비밀번호를 입력하세요').fill(account.password);await page.getByRole('button',{name:'로그인',exact:true}).click();await expect(page).toHaveURL(base+'/homepage');return page;}
 async function api(page,method,route,body,status=200){const response=await page.request.fetch(base+route,{method,headers:{Origin:base,Authorization:'Bearer '+await page.evaluate(()=>sessionStorage.getItem('safemate-auth-token')),'Idempotency-Key':randomUUID()},data:body});expect(response.status(),route).toBe(status);return response.json();}
 try{
  const adminPage=await login(admin),workerPage=await login(worker);const workerMe=await api(workerPage,'GET','/api/v1/auth/me');
  const before=await api(workerPage,'GET','/api/v1/notifications?limit=100');
  const title='[알림 연동검증] '+randomUUID().slice(0,8);report.test_title=title;
  const site=await api(adminPage,'POST','/api/v1/sites',{name:title},201);
  const doc=await api(adminPage,'POST','/api/v1/assessments',{site_id:site.site_id,title,document_state:'draft',tasks:[{name:'알림 연결 시험 작업',risk_items:[{hazard:'알림 연결 시험 위험',measures:[]}]}]},201);report.assessment_id=doc.assessment_id;
  await adminPage.goto(base+'/assessments');const row=adminPage.getByRole('row').filter({hasText:title});await row.getByRole('button',{name:'알림 보내기',exact:true}).click();
  await expect(adminPage.getByRole('heading',{name:'작성 요청 알림 보내기',exact:true})).toBeVisible();
  await expect(adminPage.getByRole('button',{name:'선택한 작업자에게 알림 보내기',exact:true})).toBeDisabled();
  const chosen=adminPage.getByRole('checkbox',{name:new RegExp('\\('+worker.username+'\\)')});await chosen.check();
  await adminPage.screenshot({path:path.join(out,'admin-recipient-picker.png'),fullPage:true});
  const requests=[];adminPage.on('request',r=>{if(new URL(r.url()).pathname==='/api/v1/notifications/reminders')requests.push({key:r.headers()['idempotency-key'],body:r.postDataJSON()});});
  let firstIds;
  await adminPage.route('**/api/v1/notifications/reminders',async route=>{const response=await route.fetch();expect(response.status()).toBe(201);firstIds=(await response.json()).notification_ids;await route.abort();},{times:1});
  await adminPage.getByRole('button',{name:'선택한 작업자에게 알림 보내기',exact:true}).click();await expect(adminPage.getByRole('alert')).toBeVisible();
  await adminPage.getByRole('button',{name:'선택한 작업자에게 알림 보내기',exact:true}).click();await expect(adminPage.getByRole('status')).toContainText('작업자 1명');
  expect(requests).toHaveLength(2);expect(requests[0].key).toBe(requests[1].key);expect(requests[1].body.recipient_ids).toEqual([workerMe.user_id]);
  await workerPage.bringToFront();await expect.poll(async()=>{const badge=workerPage.locator('.notification-count');return await badge.count()?Number(await badge.textContent()):0;},{timeout:20000}).toBe(before.unread_count+1);
  await workerPage.getByRole('button',{name:'알림',exact:true}).click();const item=workerPage.locator('.notification-item').filter({hasText:title});await expect(item).toHaveCount(1);await expect(item).toHaveClass(/unread/);
  await workerPage.screenshot({path:path.join(out,'worker-inbox.png'),fullPage:true});
  const inbox=await api(workerPage,'GET','/api/v1/notifications?limit=100');const notes=inbox.items.filter(n=>n.assessment_id===doc.assessment_id);expect(notes).toHaveLength(1);expect(firstIds).toEqual([notes[0].notification_id]);
  await item.click();await expect(workerPage).toHaveURL(base+'/assessment/draft');await expect(workerPage.getByLabel('작업명',{exact:true})).toHaveValue('알림 연결 시험 작업');
  const read=await api(workerPage,'GET','/api/v1/notifications?limit=100');expect(read.items.find(n=>n.notification_id===notes[0].notification_id).read_at).toBeGreaterThan(0);expect(read.unread_count).toBe(before.unread_count);
  await workerPage.reload();await workerPage.getByRole('button',{name:'알림',exact:true}).click();await expect(workerPage.locator('.notification-item').filter({hasText:title})).toHaveClass(/read/);
  const otherPage=await login(other);const isolated=await api(otherPage,'GET','/api/v1/notifications?limit=100');expect(isolated.items.some(n=>n.notification_id===notes[0].notification_id)).toBe(false);
  await api(otherPage,'PUT','/api/v1/notifications/'+notes[0].notification_id+'/read',undefined,404);
  await api(workerPage,'GET','/api/v1/admin/users?role=worker',undefined,403);
  await api(workerPage,'POST','/api/v1/notifications/reminders',{assessment_id:doc.assessment_id,expected_version:1,recipient_ids:[workerMe.user_id]},403);
  // Existing list row remains version 1 while a separate editor advances the document.
  const update={site_id:doc.site_id,title:doc.title,document_state:'draft',expected_version:1,tasks:[{task_id:doc.tasks[0].task_id,name:'알림 연결 시험 작업',risk_items:[{risk_item_id:doc.tasks[0].risk_items[0].risk_item_id,hazard:'알림 연결 시험 위험',measures:[]}]}]};
  await api(adminPage,'PUT','/api/v1/assessments/'+doc.assessment_id,update);
  await row.getByRole('button',{name:'알림 보내기',exact:true}).click();await adminPage.getByRole('checkbox',{name:new RegExp('\\('+worker.username+'\\)')}).check();
  await adminPage.getByRole('button',{name:'선택한 작업자에게 알림 보내기',exact:true}).click();await expect(adminPage.getByRole('alert')).toContainText('평가표가 변경됐습니다');
  const after=await api(workerPage,'GET','/api/v1/notifications?limit=100');expect(after.items.filter(n=>n.assessment_id===doc.assessment_id)).toHaveLength(1);
  report.completed=true;Object.assign(report,{worker_directory:true,explicit_recipient:true,missing_environment_variable_not_needed:true,network_retry_same_key:true,notification_rows_created:1,poll_badge_updated:true,worker_inbox:true,read_persisted:true,document_opened_from_api:true,other_account_isolated:true,worker_send_denied:true,stale_version_rejected:true,notification_id:notes[0].notification_id});
 }finally{await fs.writeFile(path.join(out,'report.json'),JSON.stringify(report,null,2));if(!report.completed)await pages[0]?.screenshot({path:path.join(out,'failure.png'),fullPage:true}).catch(()=>{});await browser.close();}
 console.log(JSON.stringify(report));
})().catch(e=>{console.error(e.message);process.exitCode=1;});
