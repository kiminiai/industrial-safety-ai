const {chromium,expect}=require('@playwright/test');
const http=require('node:http'),fs=require('node:fs/promises'),path=require('node:path');
(async()=>{
 const dist=path.resolve(process.env.SAFEMATE_TEST_DIST);const server=http.createServer(async(req,res)=>{
  const name=new URL(req.url,'http://localhost').pathname;const file=name.startsWith('/assets/')?path.join(dist,name):path.join(dist,'index.html');
  if(!file.startsWith(dist+path.sep)){res.writeHead(403).end();return;}
  try{res.setHeader('Content-Type',({'.js':'text/javascript','.css':'text/css','.html':'text/html','.png':'image/png'})[path.extname(file)]||'application/octet-stream');res.end(await fs.readFile(file));}catch{res.writeHead(404).end();}
 });await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));const base='http://127.0.0.1:'+server.address().port;
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const context=await browser.newContext({viewport:{width:390,height:844}});await context.addInitScript(()=>sessionStorage.setItem('safemate-auth-token','synthetic'));
  const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/api/v1/**',async route=>{
   const name=new URL(route.request().url()).pathname;let body={};
   if(name.endsWith('/auth/me'))body={user_id:'synthetic',username:'synthetic',role:'developer'};
   else if(name.endsWith('/notifications'))body={items:[],total:0,offset:0,unread_count:0};
   else if(name.endsWith('/telemetry/events/batch'))body={success:true,atomic:true,items:(route.request().postDataJSON().events||[]).map(e=>({event_id:e.event_id,duplicate:false}))};
   await route.fulfill({json:body});
  });await page.route('**/ready',r=>r.fulfill({json:{status:'ready'}}));
  await page.goto(base+'/assessment/draft');
  const risks=['합성 위험 A','합성 위험 B','합성 위험 C'].map(hazard=>({hazard,origin_run_id:'synthetic-run',measures:[]}));
  const state={payload:{site_id:'synthetic-site',title:'합성 시험',document_state:'draft',tasks:[{name:'합성 작업',risk_items:risks}]},review:{run_id:'synthetic-run',items:risks.map((r,i)=>({risk_index:i,proposed_reduction_measures:['합성 대책 '+(i+1)],evidence:[]}))}};
  await page.evaluate(usr=>history.replaceState({...history.state,usr},''),state);await page.reload();await page.getByRole('button',{name:'다음 단계',exact:true}).click();
  const cards=page.locator('.risk-edit-select');const target=page.locator('#ai-measure-target');
  await expect(cards.nth(0)).toHaveAttribute('aria-pressed','true');await expect(target).toContainText('적용 대상: 위험요인 1');await expect(target).toContainText('합성 위험 A');
  await page.getByRole('button',{name:'AI 제안 1 검토 후 대책에 추가',exact:true}).click();await expect(page.getByLabel('추가 위험 감소 대책 1',{exact:true})).toHaveValue('합성 대책 1');await expect(cards.nth(0)).toContainText('추가 대책 1건');
  await cards.nth(1).click();await expect(cards.nth(1)).toHaveAttribute('aria-pressed','true');await expect(target).toContainText('적용 대상: 위험요인 2');await expect(target).toContainText('합성 위험 B');await expect(page.getByLabel('추가 위험 감소 대책 1',{exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'AI 제안 1 검토 후 대책에 추가',exact:true}).click();await expect(page.getByLabel('추가 위험 감소 대책 1',{exact:true})).toHaveValue('합성 대책 2');await expect(cards.nth(1)).toContainText('추가 대책 1건');
  await cards.nth(0).click();await expect(page.getByLabel('추가 위험 감소 대책 1',{exact:true})).toHaveValue('합성 대책 1');
  await page.getByRole('button',{name:'다음 위험요인',exact:true}).click();
  await expect(cards.nth(1)).toHaveAttribute('aria-expanded','true');await expect(page).toHaveURL(base+'/assessment/draft');
  await page.getByRole('button',{name:'다음 위험요인',exact:true}).click();
  await expect(cards.nth(2)).toHaveAttribute('aria-expanded','true');await expect(page.getByRole('button',{name:'최종 검토',exact:true})).toBeVisible();
  await cards.nth(1).click();await page.getByLabel('현재 시행 중인 조치',{exact:true}).fill('합성 수정 내용');
  await cards.nth(2).click();await page.getByRole('button',{name:'다음 위험요인',exact:true}).click();
  await expect(cards.nth(1)).toHaveAttribute('aria-expanded','true');
  await fs.mkdir(path.resolve('output/risk-sequence-1118'),{recursive:true});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:path.resolve('output/risk-sequence-1118/mobile-inline.png'),fullPage:true});
  await page.getByRole('button',{name:'최종 검토',exact:true}).click();await expect(page).toHaveURL(base+'/assessment/confirm');
  expect(errors).toEqual([]);
  console.log('Three-risk sequential review, inline panels, edited-item revisit and final-review checks passed. Synthetic UI only.');
 }finally{await browser.close();await new Promise(resolve=>server.close(resolve));}
})().catch(e=>{console.error(e.message);process.exitCode=1;});
