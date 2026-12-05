const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
const {spawn,execSync}=require('node:child_process');
const fs=require('node:fs'), os=require('node:os'), path=require('node:path');
const dir=fs.mkdtempSync(path.join(os.tmpdir(),'qtcl-'));
const db=path.join(dir,'sessions.sqlite');const base='http://127.0.0.1:18765';
let proc,browser;
async function start(){proc=spawn(process.env.PYTHON||'python3',['server.py','--db',db,'--port','18765'],{stdio:'inherit',env:process.env});for(let i=0;i<100;i++){try{if((await fetch(base)).ok)return;}catch{}await new Promise(r=>setTimeout(r,100));}throw Error('SERVER_START');}
async function stop(){if(proc&&proc.exitCode===null){const exit=new Promise(r=>proc.once('exit',r));proc.kill();await exit;}}
(async()=>{try{await start();browser=await chromium.launch({executablePath:execSync('which google-chrome || which chromium',{encoding:'utf8'}).trim(),args:['--no-sandbox']});const ctx=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true});await ctx.route('**/*',r=>r.request().url().startsWith(base+'/')?r.continue():r.abort());const page=await ctx.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
async function wait(rev){await page.waitForFunction(n=>window.getData?.()?.state.revision===n&&document.querySelector('#status').textContent.startsWith('완료'),rev);await page.waitForFunction(()=>window.QTChart?.getChart()?.getDataList().length===getData().snapshot.bars.length);}
async function click(name,rev){await page.locator('#'+name).tap();await wait(rev);}
await page.goto(base);await wait(0);assert.equal(await page.evaluate(()=>getData().snapshot.bars.length),1200);assert.equal(await page.evaluate(()=>getData().chart.renderer_contract),'quantrade_chart_v1');
await page.waitForFunction(()=>QTChart.getChart().getIndicators({name:'QT_NATIVE_MA'})[0]?.result?.length===1200);
assert.equal(await page.evaluate(()=>{const i=QTChart.getChart().getIndicators({name:'QT_NATIVE_MA'})[0];const d=getData();return Object.entries(d.series).every(([k,vs])=>vs.every((v,j)=>v===null?i.result[j][k]===undefined:i.result[j][k]===v))}),true);console.log('PASS native chart series parity');
await page.locator('#draw').tap();const coords=await page.evaluate(()=>{const q=QTChart.getChart(),b=q.getDataList(),r=document.querySelector('#chart').getBoundingClientRect();return [b.length-18,b.length-6].map(j=>{const p=q.convertToPixel({dataIndex:j,value:b[j].close},{absolute:true});return{x:r.left+p.x,y:r.top+p.y}})});for(const c of coords)await page.touchscreen.tap(c.x,c.y);await wait(2);assert.equal(await page.evaluate(()=>Object.keys(getData().state.objects).length),1);console.log('PASS user touch selection and persistent object');
await click('analyze',3);await click('mock',4);await click('revise',5);await click('save',6);const before=await page.evaluate(()=>getData());assert.equal(Object.keys(before.state.hypotheses).length,1);assert.equal(await page.evaluate(()=>QTChart.getChart().getOverlays().length),2);console.log('PASS research workflow');
await stop();await start();await page.reload();await wait(6);assert.deepEqual(await page.evaluate(()=>getData()),before);console.log('PASS real HTTP and SQLite restart');
await click('maadd',7);await click('madel',8);await page.locator('[data-frame=W]').tap();await wait(9);assert.equal(await page.evaluate(()=>getData().snapshot.frame),'W');assert.deepEqual(errors,[]);console.log('PASS indicator changes and timeframe switch');
assert.equal((await fetch(base+'/new',{method:'POST',body:'{}'})).status,403);console.log('PASS denied unauthenticated mutation');await page.screenshot({path:'mobile-native.png',fullPage:true});}finally{if(browser)await browser.close();await stop();fs.rmSync(dir,{recursive:true,force:true});}})().catch(e=>{console.error(e);process.exit(1)});
