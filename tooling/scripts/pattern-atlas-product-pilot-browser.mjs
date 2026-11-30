#!/usr/bin/env node
/** Real independently compiled React + shipped Python service, no API mocks.
 * Operate the actual generated form/table/status UI; verify persisted records
 * through read-only HTTP. All accounts and DB files are disposable fixtures.
 */
import assert from 'node:assert/strict';
import { spawn, spawnSync, execFileSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { launchChromiumCdp } from './chromium-cdp-start.mjs';

const pause = ms => new Promise(done => setTimeout(done, ms));
async function until(check, label, timeout = 25000) {
  const start = Date.now();
  while (Date.now() - start < timeout) {
    if (await check()) return;
    await pause(150);
  }
  throw Error(label + ' timed out');
}
async function freePort() {
  const server = createServer();
  await new Promise((done, reject) => {server.once('error',reject);server.listen(0,'127.0.0.1',done);});
  const port = server.address().port;
  await new Promise((done,reject) => server.close(error => error ? reject(error) : done()));
  return port;
}
async function stop(child, tree = false) {
  if (!child || child.exitCode !== null || child.signalCode !== null) return;
  if (tree && process.platform === 'win32') {
    try { execFileSync('taskkill',['/PID',String(child.pid),'/T','/F'],{stdio:'ignore',timeout:5000}); } catch { child.kill(); }
  } else child.kill();
  await until(() => child.exitCode !== null || child.signalCode !== null, 'process stop', 10000);
}
assert(process.env.FF_PILOT_BUILT_EXPORT && process.env.FF_PILOT_EVIDENCE, 'Missing built export or evidence path');
const source = resolve(process.env.FF_PILOT_BUILT_EXPORT);
const evidence = resolve(process.env.FF_PILOT_EVIDENCE);
const root = mkdtempSync(join(tmpdir(),'ff-r1-browser-'));
const app = join(root,'app');
let server, chrome, socket;
const checks = [], layouts = [];
const pass = id => {checks.push(id);console.log('PASS',id);};
try {
  mkdirSync(app);
  for (const name of ['package.json','atlas.studio.json','StudioApp.tsx','pages','dist']) cpSync(join(source,name),join(app,name),{recursive:true});
  mkdirSync(join(app,'management'));
  for (const name of ['db.py','server.py','maintenance.py','page-permissions.json','pilot_server.py','pilot_records.py','pilot_maintenance.py'])
    cpSync(join(source,'management',name),join(app,'management',name));
  assert(!existsSync(join(app,'management','instance')));
  assert.match(readFileSync(join(app,'dist','index.html'),'utf8'),/\/assets\/.*\.js/);
  const python = process.platform === 'win32' ? 'python' : 'python3';
  const password = randomBytes(24).toString('hex');
  const bootstrap = spawnSync(python,['-c',[
    'import os,sys',
    "sys.path.insert(0,'management')",
    'from pilot_server import PilotApp',
    'from db import create_admin',
    "p='management/instance/pilot-r1.sqlite3'",
    'PilotApp(p)',
    "create_admin(p,'r1browser',os.environ['FF_TEST_PASSWORD'])"
  ].join(';')],{cwd:app,env:{...process.env,FF_TEST_PASSWORD:password},stdio:'ignore',timeout:30000});
  assert.equal(bootstrap.status,0,'Isolated browser fixture bootstrap failed');
  const port = await freePort(), debug = await freePort();
  assert.notEqual(port,debug);
  const origin = 'http://127.0.0.1:'+port;
  const env = {...process.env};
  delete env.FF_MANAGEMENT_ALLOWED_ORIGIN;delete env.FF_MANAGEMENT_SECURE_COOKIE;
  server = spawn(python,['management/pilot_server.py','--port',String(port)],{cwd:app,env,stdio:'ignore'});
  await until(async()=>{assert.equal(server.exitCode,null,'Pilot service exited');try{return (await fetch(origin+'/healthz')).ok;}catch{return false;}},'pilot HTTP startup');
  chrome = await launchChromiumCdp({executable:process.env.CHROMIUM_BIN||'google-chrome',port:debug,profileRoot:join(root,'profile')});
  const tab = await fetch('http://127.0.0.1:'+debug+'/json/new?about:blank',{method:'PUT'});
  assert.equal(tab.status,200);
  socket = new WebSocket((await tab.json()).webSocketDebuggerUrl);
  await new Promise((done,reject)=>{socket.addEventListener('open',done,{once:true});socket.addEventListener('error',reject,{once:true});});
  let seq=0; const pending=new Map(), exceptions=[];
  socket.addEventListener('message',event=>{
    const data=JSON.parse(String(event.data));
    if(data.method==='Runtime.exceptionThrown') exceptions.push(data.params?.exceptionDetails?.text||'browser exception');
    const p=pending.get(data.id);
    if(p){pending.delete(data.id);clearTimeout(p.timer);if(data.error)p.reject(Error('CDP command failed'));else p.done(data.result);}
  });
  function call(method,params={}){
    return new Promise((done,reject)=>{
      const id=++seq;
      const timer=setTimeout(()=>{pending.delete(id);reject(Error(method+' timed out'));},15000);
      pending.set(id,{done,reject,timer});socket.send(JSON.stringify({id,method,params}));
    });
  }
  async function evaluate(expression){
    const res=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
    assert(!res.exceptionDetails,'browser evaluation failed');return res.result?.value;
  }
  const js=JSON.stringify;
  async function click(selector,label){
    // Only poll for presence/enabled state; the actual click is executed once.
    await until(()=>evaluate('(()=>{const e=document.querySelector('+js(selector)+');return !!(e&&e.getClientRects().length&&!e.disabled&&e.getAttribute("aria-disabled")!=="true")})()'),label);
    assert(await evaluate('(()=>{const e=document.querySelector('+js(selector)+');e.click();return true})()'),label);
  }
  async function textButton(label,scope='body'){
    const lookup='[...document.querySelectorAll('+js(scope+' button')+')].find(e=>e.getClientRects().length&&!e.disabled&&e.textContent.replace(/\\s/g,"")==='+js(label.replace(/\s/g,''))+')';
    await until(()=>evaluate('Boolean('+lookup+')'),label);
    assert(await evaluate('(()=>{const e='+lookup+';if(!e)return false;e.click();return true})()'),label);
  }
  async function fill(label,value,scope='body'){
    const selector=scope+' input[aria-label="'+label+'"]';
    await until(()=>evaluate('Boolean(document.querySelector('+js(selector)+'))'),label);
    assert(await evaluate('(()=>{const e=document.querySelector('+js(selector)+');e.focus();e.select();return true})()'));
    await call('Input.insertText',{text:value});
  }
  const table='.pa-studio-remote-table';
  const rowText=name=>evaluate('([...document.querySelectorAll('+js(table+' tbody tr')+')].find(e=>e.textContent.includes('+js(name)+'))?.textContent||"")');
  async function rowAction(name,label){
    const expr='(()=>{const row=[...document.querySelectorAll('+js(table+' tbody tr')+')].find(e=>e.textContent.includes('+js(name)+'));return [...(row?.querySelectorAll("button")||[])].find(e=>!e.disabled&&e.textContent.replace(/\\s/g,"")==='+js(label)+')})()';
    await until(()=>evaluate('Boolean('+expr+')'),name+' '+label);
    assert(await evaluate('(()=>{const e='+expr+';if(!e)return false;e.click();return true})()'));
  }
  async function navigate(id){
    await click('a[href="#/'+id+'"]','navigation '+id);
    await until(()=>evaluate('location.hash==='+js('#/'+id)+' && !!document.querySelector('+js(table)+')'),id+' table');
  }
  async function api(path){
    return evaluate('(async()=>{const r=await fetch('+js('/api/system/'+path)+',{cache:"no-store",credentials:"same-origin"});if(!r.ok)throw Error("HTTP "+r.status);return (await r.json()).data})()');
  }
  async function assertLayout(name, mobile=false){
    await evaluate('document.fonts.ready.then(()=>true)');
    const metrics=await evaluate(`(()=>{const rect=s=>{const e=document.querySelector(s),r=e.getBoundingClientRect();return {x:r.x,width:r.width,height:r.height};};return {viewport:document.documentElement.clientWidth,scrollWidth:document.documentElement.scrollWidth,shell:rect('.atlas-app-shell'),sidebar:rect('aside.atlas-app-sidebar'),main:rect('.atlas-app-main'),table:rect('.pa-studio-remote-table')};})()`);
    layouts.push({name,mobile,...metrics});
    // Persist measurements before asserting so a failure has diagnostic evidence.
    mkdirSync(evidence,{recursive:true});
    writeFileSync(join(evidence,'pilot-layout.json'),JSON.stringify(layouts,null,2)+'\n');
    assert(metrics.viewport >= (mobile?350:1000),name+' invalid viewport');
    assert(metrics.shell.width >= metrics.viewport-4,name+' shell collapsed: '+JSON.stringify(metrics));
    assert(metrics.main.width >= (mobile?metrics.viewport-4:metrics.viewport-metrics.sidebar.width-4),name+' main collapsed');
    assert(metrics.table.width >= metrics.main.width-52,name+' table collapsed');
    assert(metrics.scrollWidth <= metrics.viewport+4,name+' page horizontal overflow');
    assert(metrics.table.height>40,name+' table not rendered');
    console.log('LAYOUT PASS',name,JSON.stringify(metrics));
  }
  async function capture(name){
    await evaluate('window.scrollTo(0,0);true');
    await until(()=>evaluate('!document.querySelector(".ant-message-notice, .ant-popconfirm:not(.ant-popover-hidden), .ant-modal-wrap:not([style*=none])")'),'transient overlay closed',8000);
    await pause(200);
    mkdirSync(evidence,{recursive:true});
    const shot=await call('Page.captureScreenshot',{format:'png',fromSurface:true});
    writeFileSync(join(evidence,name+'.png'),Buffer.from(shot.data,'base64'));
  }
  await call('Page.enable');await call('Runtime.enable');
  await call('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
  await call('Page.navigate',{url:origin+'/#/pilot-devices'});
  await until(()=>evaluate('!!document.querySelector("input[aria-label=管理账号]")'),'login gate');
  assert.equal(await evaluate('!!document.querySelector('+js(table)+')'),false,'Unauthenticated table mounted');
  await fill('管理账号','r1browser');await fill('管理密码',password);
  await textButton('登录系统管理');
  await until(()=>evaluate('!!document.querySelector('+js(table)+')'),'authenticated device table');
  await assertLayout('devices-desktop');
  pass('login gate and real session');
  await textButton('＋ 新增');
  await fill('设备编号（英文或数字）','R1-DEVICE','.ant-modal');
  await fill('设备名称','浏览器验收设备','.ant-modal');
  await fill('负责人','实验室','.ant-modal');
  await textButton('确认新增','.ant-modal');
  await until(async()=> (await rowText('R1-DEVICE')).includes('启用'),'created device visible');
  const devices=await api('pilot/devices');
  assert.equal(devices.total,1);assert.equal(devices.items[0].code,'R1-DEVICE');
  await rowAction('R1-DEVICE','选择');
  await click('[aria-label="切换记录状态"][aria-checked="true"]','selected device switch');
  await textButton('确定','.ant-popconfirm-buttons');
  await until(async()=> (await rowText('R1-DEVICE')).includes('停用'),'device status updated');
  assert.equal((await api('pilot/devices')).items[0].etag,'"rev-2"');
  await until(()=>evaluate('!!document.querySelector(\'[aria-label="切换记录状态"][aria-checked="false"]:not(:disabled)\')'),'device switch reconciles disabled state');
  // Repeated operation on the same selection must work without reselecting.
  await click('[aria-label="切换记录状态"][aria-checked="false"]','re-enable selected device');
  await textButton('确定','.ant-popconfirm-buttons');
  await until(async()=> (await rowText('R1-DEVICE')).includes('启用'),'device re-enabled');
  await until(()=>evaluate('!!document.querySelector(\'[aria-label="切换记录状态"][aria-checked="true"]:not(:disabled)\')'),'device switch reconciles enabled state');
  await click('[aria-label="切换记录状态"][aria-checked="true"]','disable selected device again');
  await textButton('确定','.ant-popconfirm-buttons');
  await until(async()=> (await rowText('R1-DEVICE')).includes('停用'),'device disabled again');
  await until(()=>evaluate('!!document.querySelector(\'[aria-label="切换记录状态"][aria-checked="false"]:not(:disabled)\')'),'device switch reconciles again');
  assert.equal((await api('pilot/devices')).items[0].etag,'"rev-4"');
  pass('UI create and selected-row conditional PATCH');
  pass('same selection repeated status updates and authoritative switch reconciliation');
  await fill('表格搜索','R1-DEVICE',table);
  await textButton('查询',table);
  await until(async()=> (await rowText('R1-DEVICE')).includes('停用'),'filtered row');
  await assertLayout('devices-populated-desktop');
  await capture('01-device-status');
  await call('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:false});
  await pause(200);
  await assertLayout('devices-mobile',true);
  await capture('03-device-mobile');
  await call('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
  await pause(200);
  await navigate('pilot-tasks');
  await textButton('＋ 新增');
  await fill('关联设备编号','R1-DEVICE','.ant-modal');
  await fill('任务名称','浏览器验收任务','.ant-modal');
  await fill('负责人','实验室','.ant-modal');
  await textButton('确认新增','.ant-modal');
  await until(async()=> (await rowText('浏览器验收任务')).includes('进行中'),'created task visible');
  await rowAction('浏览器验收任务','选择');
  await click('[aria-label="切换记录状态"][aria-checked="true"]','selected task switch');
  await textButton('确定','.ant-popconfirm-buttons');
  await until(async()=> (await rowText('浏览器验收任务')).includes('已完成'),'task status updated');
  assert.equal((await api('pilot/tasks')).items[0].status,'已完成');
  await until(()=>evaluate('!!document.querySelector(\'[aria-label="切换记录状态"][aria-checked="false"]:not(:disabled)\')'),'completed task switch reconciles');
  await assertLayout('tasks-desktop');
  await capture('02-task-completed');
  pass('UI create related task and complete task');
  await navigate('pilot-devices');
  await rowAction('R1-DEVICE','删除');
  await textButton('确认删除','.ant-popconfirm-buttons');
  await until(()=>evaluate('document.querySelector('+js(table)+')?.textContent.includes("删除冲突")'),'referenced device deletion denied');
  assert.equal((await api('pilot/devices')).total,1);
  pass('visible dependency-conflict rejection');
  await navigate('pilot-tasks');
  await rowAction('浏览器验收任务','删除');
  await textButton('确认删除','.ant-popconfirm-buttons');
  await until(async()=> !(await rowText('浏览器验收任务')),'task removed');
  assert.equal((await api('pilot/tasks')).total,0);
  await navigate('pilot-devices');
  await rowAction('R1-DEVICE','删除');
  await textButton('确认删除','.ant-popconfirm-buttons');
  await until(async()=> !(await rowText('R1-DEVICE')),'device removed');
  assert.equal((await api('pilot/devices')).total,0);
  const audit=await api('logs/operations?pageSize=50');
  assert.deepEqual(audit.items.filter(x=>x.action.startsWith('pilot-')).map(x=>x.action).sort(),
    ['pilot-create','pilot-create','pilot-delete','pilot-delete','pilot-status','pilot-status','pilot-status','pilot-status']);
  pass('UI deletion order and persisted audit');
  await textButton('退出系统管理');
  await until(()=>evaluate('!!document.querySelector("input[aria-label=管理账号]")'),'logout login gate');
  assert.equal(await evaluate('(async()=> (await fetch("/api/system/pilot/devices")).status)()'),401);
  assert.equal(exceptions.length,0,'Unexpected browser exceptions');
  pass('logout revokes session');
  mkdirSync(evidence,{recursive:true});
  writeFileSync(join(evidence,'pilot-browser.json'),JSON.stringify({status:'AUTOMATED_PASS',sourceCommit:process.env.GITHUB_SHA||'local',platform:process.platform,checks,layouts},null,2)+'\n');
} finally {
  socket?.close();
  try {await stop(chrome,true);} finally {
    try {await stop(server);} finally {rmSync(root,{recursive:true,force:true,maxRetries:8,retryDelay:250});}
  }
}
