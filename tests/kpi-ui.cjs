// UI-only verification against explicit synthetic responses; no company data or live service.
const {chromium,expect}=require('@playwright/test');
const http=require('node:http');
const fs=require('node:fs/promises');
const path=require('node:path');

(async()=>{
 const dist=path.resolve(process.env.SAFEMATE_TEST_DIST || path.join(__dirname,'../dist'));
 const out=path.resolve(__dirname,'../test-results/kpi');await fs.mkdir(out,{recursive:true});
 const examples=path.resolve(__dirname,'../../backend-publish-1111/backend/examples/kpi');
 const packet=JSON.parse(await fs.readFile(path.join(examples,'synthetic-complete.json'),'utf8'));
 const report=JSON.parse(await fs.readFile(path.join(examples,'synthetic-report.json'),'utf8'));
 const server=http.createServer(async(req,res)=>{
  const name=new URL(req.url,'http://localhost').pathname;
  const file=name.startsWith('/assets/')?path.join(dist,name):path.join(dist,'index.html');
  if(!file.startsWith(dist+path.sep)){res.writeHead(403).end();return;}
  try {const data=await fs.readFile(file);const ext=path.extname(file);
   res.setHeader('Content-Type',({'.html':'text/html','.js':'text/javascript','.css':'text/css','.png':'image/png'})[ext]||'application/octet-stream');res.end(data);
  }catch{res.writeHead(404).end();}
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const base='http://127.0.0.1:'+server.address().port;
 let browser;
 try {
  browser=await chromium.launch({channel:'chrome',headless:true});
  for(const role of ['developer','admin','worker']){
   const context=await browser.newContext({viewport:{width:1440,height:1000}});
   await context.addInitScript(role=>{sessionStorage.setItem('safemate-auth-token','synthetic-only');sessionStorage.setItem('userRole',role);},role);
   const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
   await page.route('**/api/v1/**',async route=>{
    const url=new URL(route.request().url());let body={};
    if(url.pathname.endsWith('/capabilities'))body={field_observations:{enabled:true}};
    else if(url.pathname.endsWith('/notifications'))body={items:[],total:0,offset:0,unread_count:0};
    else if(url.pathname.endsWith('/auth/me'))body={role,username:'synthetic',user_id:'synthetic-1'};
    else if(url.pathname.endsWith('/kpi/calculate'))body=report;
    else if(url.pathname.includes('/kpi/packets/'))body={packet,report};
    else if(url.pathname.endsWith('/telemetry/events/batch'))body={success:true,atomic:true,items:[]};
    await route.fulfill({json:body});
   });
   await page.route('**/ready',r=>r.fulfill({json:{status:'ready'}}));
   await page.goto(base+'/kpi');
   await expect(page.locator('a[href="/kpi"]')).toHaveCount(role==='developer'?1:0);
   await expect(page.locator('a[href="/observations/new"]')).toHaveCount(role==='developer'?1:0);
   if(role==='developer'){
    await expect(page.getByRole('heading',{name:'KPI 측정·검증'})).toBeVisible();
    await page.getByText('측정 기록 직접 입력·수정',{exact:true}).click();
    await page.getByLabel('측정 기록 JSON',{exact:true}).fill(JSON.stringify(packet));
    await page.getByRole('button',{name:'계산',exact:true}).click();
    await expect(page.locator('tbody tr')).toHaveCount(17);
    await expect(page.getByRole('status')).toContainText('아직 보관하지 않음');
    await page.getByPlaceholder('예: verification-1117-01').fill('synthetic-ui');
    await page.getByRole('button',{name:'측정 기록 보관',exact:true}).click();
    await expect(page.getByRole('status')).toContainText('보관 완료');
    const download=page.waitForEvent('download');await page.getByRole('button',{name:'CSV 내려받기'}).click();
    expect((await download).suggestedFilename()).toBe('kpi-measurement.csv');
    await page.getByText('측정 기록 직접 입력·수정',{exact:true}).click();
    await page.screenshot({path:path.join(out,'admin-kpi.png'),fullPage:true});
    await page.getByText('측정 기록 직접 입력·수정',{exact:true}).click();
    await page.getByLabel('측정 기록 JSON',{exact:true}).fill('{');
    await page.getByRole('button',{name:'계산',exact:true}).click();
    await expect(page.getByRole('alert')).toBeVisible();await expect(page.locator('tbody tr')).toHaveCount(0);
   }else{
    await expect(page.getByRole('alert')).toContainText('개발자 전용');
    await expect(page.getByRole('button',{name:'계산',exact:true})).toHaveCount(0);
   }
   await page.goto(base+'/observations/new');
   if(role==='developer')await expect(page.getByRole('heading',{name:'작업 관찰 시작',exact:true})).toBeVisible();
   else await expect(page).toHaveURL(base+'/homepage');
   expect(errors).toEqual([]);await context.close();
  }
  await fs.writeFile(path.join(out,'report.json'),JSON.stringify({source:'synthetic_mock_api',passed:true,
   checks:['17 rows','calculation','immutable-save UI','CSV download','invalid JSON clears result','worker blocked','no page errors']},null,2));
  console.log('KPI UI synthetic checks passed.');
 }finally{if(browser)await browser.close();await new Promise(resolve=>server.close(resolve));}
})().catch(e=>{console.error(e);process.exitCode=1;});
