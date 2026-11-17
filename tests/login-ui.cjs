const {chromium, expect}=require('@playwright/test');
const fs=require('node:fs/promises');
const path=require('node:path');
(async()=>{
 const base=process.argv[2],out=path.resolve(process.argv[3]);
 if(!/^http:\/\/127\.0\.0\.1:5187$|^https:\/\/[a-z0-9.-]+\.ts\.net$/.test(base))throw Error('Use isolated local UI or team HTTPS');
 const privatePath=process.env.SAFEMATE_LOGIN_ACCOUNTS;
 if(!privatePath)throw Error('Private account file required');
 const {accounts}=JSON.parse(await fs.readFile(privatePath,'utf8'));await fs.mkdir(out,{recursive:true});
 const browser=await chromium.launch({channel:'chrome',headless:true});const report={completed:false,roles:[],passwords_recorded:false};
 try{
  for(const account of accounts){
   const context=await browser.newContext();const page=await context.newPage();page.setDefaultTimeout(20000);
   const errors=[];page.on('pageerror',e=>errors.push(e.message));
   await page.goto(base+'/assessments');await expect(page.getByRole('button',{name:'로그인',exact:true})).toBeVisible();await expect(page).toHaveURL(base+'/');
   const anonymous=await page.request.get(base+'/api/v1/sites');expect(anonymous.status()).toBe(401);
   await page.getByPlaceholder('아이디로 입력하세요').fill(account.username);
   await page.getByPlaceholder('비밀번호를 입력하세요').fill('synthetic-wrong-password');
   await page.getByRole('button',{name:'로그인',exact:true}).click();await expect(page.locator('.login-error')).toBeVisible();
   await page.getByPlaceholder('비밀번호를 입력하세요').fill(account.password);
   await page.getByRole('button',{name:'로그인',exact:true}).click();await expect(page).toHaveURL(base+'/homepage');
   expect(await page.evaluate(()=>sessionStorage.getItem('userRole'))).toBe(account.role);
   const inspect=()=>page.evaluate(async()=>{
    const token=sessionStorage.getItem('safemate-auth-token');const headers={Authorization:'Bearer '+token};
    const me=await fetch('/api/v1/auth/me',{headers});const user=await me.json();
    const admin=await fetch('/api/v1/admin/overview',{headers});const sites=await fetch('/api/v1/sites',{headers});
    return {me:me.status,role:user.role,admin:admin.status,sites:sites.status};
   });
   const info=await inspect();expect(info).toEqual({me:200,role:account.role,admin:account.role==='admin'?200:403,sites:200});
   await page.reload();await expect(page).toHaveURL(base+'/homepage');await expect(page.getByRole('button',{name:'마이페이지',exact:true})).toBeVisible();
   await page.goto(base+'/assessments');await expect(page.locator('main')).toBeVisible();expect((await inspect()).sites).toBe(200);
   await page.screenshot({path:path.join(out,account.role+'-authenticated.png'),fullPage:true});
   if(account.role==='worker'){
    await page.evaluate(()=>sessionStorage.setItem('userRole','admin'));
    expect((await inspect()).admin).toBe(403);
    await page.reload();await expect.poll(()=>page.evaluate(()=>sessionStorage.getItem('userRole'))).toBe('worker');
   }
   // The response is inspected in memory only; no token is written to the report.
   const logoutWait=page.waitForResponse(r=>r.url()===base+'/api/v1/auth/logout'&&r.request().method()==='POST');
   await page.getByRole('button',{name:'마이페이지',exact:true}).click();await page.getByRole('button',{name:'로그아웃',exact:true}).click();
   const response=await logoutWait;expect(response.status()).toBe(200);
   const oldAuth=response.request().headers().authorization;
   await expect(page.getByRole('button',{name:'로그인',exact:true})).toBeVisible();
   expect(await page.evaluate(()=>sessionStorage.getItem('safemate-auth-token'))).toBeNull();
   expect((await page.request.get(base+'/api/v1/auth/me',{headers:{Authorization:oldAuth}})).status()).toBe(401);
   // Bogus/expired session cannot restore a protected route.
   await page.evaluate(()=>{sessionStorage.setItem('safemate-auth-token','expired-test-token');sessionStorage.setItem('userRole','admin');});
   await page.goto(base+'/homepage');await expect(page).toHaveURL(base+'/');await expect(page.getByRole('button',{name:'로그인',exact:true})).toBeVisible();
   expect(await page.evaluate(()=>sessionStorage.getItem('safemate-auth-token'))).toBeNull();
   expect(errors).toEqual([]);
   report.roles.push({role:account.role,real_db_login:true,wrong_password_rejected:true,anonymous_api_status:401,admin_status:info.admin,reload_restored:true,assessment_page_loaded:true,logout_revoked:true,expired_session_cleared:true,page_errors:0});
   await context.close();
  }
  report.completed=true;
 }finally{await browser.close();await fs.writeFile(path.join(out,'report.json'),JSON.stringify(report,null,2));}
 console.log(JSON.stringify(report));
})().catch(e=>{console.error(e.message);process.exitCode=1;});
