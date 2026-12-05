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
async function click(name,rev){const panel=['maadd','madel'].includes(name)?'indicators':'research';if(!await page.locator('#'+name).isVisible())await page.locator('[data-panel='+panel+']').tap();await page.locator('#'+name).tap();await wait(rev);}
await page.goto(base);await wait(0); const area=()=>page.evaluate(()=>{const c=document.querySelector('#chart').getBoundingClientRect(),w=document.querySelector('#workspace').getBoundingClientRect();return {ratio:c.height/w.height,overflow:document.documentElement.scrollWidth>innerWidth,rail:document.querySelector('#rail').getBoundingClientRect().width};}); for(const [width,height] of [[320,640],[390,844],[844,390],[1280,800]]){await page.setViewportSize({width,height});const a=await area();assert(a.ratio>=.6,JSON.stringify(a));assert(!a.overflow);assert(a.rail<=64);await page.waitForTimeout(100);console.log('LAYOUT',width,height,JSON.stringify(a));}await page.setViewportSize({width:844,height:390});await page.waitForTimeout(150);await page.screenshot({path:'landscape-v04.png'});await page.setViewportSize({width:390,height:844});await page.waitForTimeout(150);assert.equal(await page.evaluate(()=>getData().snapshot.bars.length),1200);assert.equal(await page.evaluate(()=>getData().chart.renderer_contract),'quantrade_chart_v1');
await page.waitForFunction(()=>QTChart.getChart().getIndicators({name:'QT_NATIVE_MA'})[0]?.result?.length===1200);
assert.equal(await page.evaluate(()=>{const i=QTChart.getChart().getIndicators({name:'QT_NATIVE_MA'})[0];const d=getData();return Object.entries(d.series).every(([k,vs])=>vs.every((v,j)=>v===null?i.result[j][k]===undefined:i.result[j][k]===v))}),true);console.log('PASS native chart series parity');
await page.evaluate(()=>window.originalChart=QTChart.getChart());await page.locator('#draw').tap();const coords=await page.evaluate(()=>{const q=QTChart.getChart(),b=q.getDataList(),r=document.querySelector('#chart').getBoundingClientRect();return [b.length-18,b.length-6].map(j=>{const p=q.convertToPixel({dataIndex:j,value:b[j].close},{absolute:true});return{x:r.left+p.x,y:r.top+p.y}})});for(const c of coords)await page.touchscreen.tap(c.x,c.y);await wait(2);assert.equal(await page.evaluate(()=>Object.keys(getData().state.objects).length),1);console.log('PASS user touch selection and persistent object');
await click('analyze',3);await click('mock',4);await click('revise',5);await click('save',6);const before=await page.evaluate(()=>getData());assert.equal(Object.keys(before.state.hypotheses).length,1);assert.equal(await page.evaluate(()=>QTChart.getChart().getOverlays().length),2);console.log('PASS research workflow');
await stop();await start();await page.reload();await wait(6);assert.deepEqual(await page.evaluate(()=>getData()),before);console.log('PASS real HTTP and SQLite restart');
await page.evaluate(()=>window.originalChart=QTChart.getChart());await page.locator('[data-panel=indicators]').tap();await page.locator('#period').fill('120');await click('maadd',7);assert(await page.evaluate(()=>getData().state.periods.includes(120)));assert(await page.evaluate(()=>QTChart.getChart()===window.originalChart));await page.locator('[aria-label="SMA 120 표시 전환"]').first().tap();assert.equal(await page.evaluate(()=>getData().state.revision),7);await click('madel',8);assert(await page.evaluate(()=>!getData().state.periods.includes(120)));await page.locator('#panel-close').tap();await page.locator('#frame-select').selectOption('W');await wait(9);assert.equal(await page.evaluate(()=>getData().snapshot.frame),'W');assert.deepEqual(errors,[]);console.log('PASS indicator changes and timeframe switch');

await page.locator('#frame-select').selectOption('D');await wait(10);
await page.setViewportSize({width:844,height:390});await page.waitForTimeout(150);
if(process.env.QT_OLD_BACKEND==='1'){assert(!await page.locator('[data-panel=drawing]').isVisible());assert(await page.locator('[data-tool=trend]').isDisabled());console.log('PASS old backend capability lock');}
else{
await page.locator('[data-panel=drawing]').tap();
await page.locator('#snap').check();
async function draw(tool,offsets,rev){if(!await page.locator('[data-tool='+tool+']').isVisible())await page.locator('[data-panel=drawing]').tap();await page.locator('[data-tool='+tool+']').tap();const positions=await page.evaluate(offsets=>{const q=QTChart.getChart(),b=q.getDataList(),r=document.querySelector('#chart').getBoundingClientRect();return offsets.map(k=>{const j=b.length-k,p=q.convertToPixel({dataIndex:j,value:b[j].close},{absolute:true});return{x:r.left+p.x,y:r.top+p.y}})},offsets);for(const p of positions)await page.touchscreen.tap(p.x,p.y);await wait(rev);}
await draw('trend',[22,8],11);await draw('horizontal',[12],12);await draw('channel',[25,15,6],13);
const key=await page.evaluate(()=>Object.keys(getData().state.objects).find(k=>getData().state.objects[k].tool==='trend'));
assert.equal(await page.evaluate(()=>Object.values(getData().state.objects).filter(o=>o.kind==='drawing').length),3);
assert.equal(await page.evaluate(()=>QTChart.getChart().getOverlays().filter(o=>o.name.startsWith('QT_DRAW_')).length),3);
await page.locator('[data-panel=layers]').tap();await page.locator('#layers-list .layer').filter({hasText:'trend'}).getByText('편집',{exact:true}).tap();await page.locator('#drawing-label').fill('연구 추세선');await page.locator('#drawing-color').selectOption('red');await page.locator('#drawing-save').tap();await wait(14);
assert.equal(await page.evaluate(k=>getData().state.objects[k].label,key),'연구 추세선');
await page.locator('#undo').tap();await wait(15);assert.equal(await page.evaluate(k=>getData().state.objects[k].label,key),'');
await page.locator('#redo').tap();await wait(16);assert.equal(await page.evaluate(k=>getData().state.objects[k].label,key),'연구 추세선');
await page.locator('#drawing-delete').tap();await wait(17);assert.equal(await page.evaluate(k=>getData().state.objects[k],key),undefined);
await page.locator('#undo').tap();await wait(18);assert.equal(await page.evaluate(k=>getData().state.objects[k].label,key),'연구 추세선');
const saved=await page.evaluate(()=>getData());await stop();await start();await page.reload();await wait(18);assert.deepEqual(await page.evaluate(()=>getData()),saved);assert.equal(await page.evaluate(()=>QTChart.getChart().getOverlays().filter(o=>o.name.startsWith('QT_DRAW_')).length),3);
console.log('PASS semantic drawing touch / style / delete / undo redo / restart');await page.screenshot({path:'landscape-v05.png'});
}

const rev=await page.evaluate(()=>getData().state.revision);
await page.locator('[data-panel=commands]').tap();await page.locator('#command-search').fill('SMA 120 추가');await page.locator('#command-results').getByText('SMA 120 추가',{exact:true}).tap();await wait(rev+1);assert(await page.evaluate(()=>getData().state.periods.includes(120)));
await page.locator('#command-search').fill('매수 주문');assert.equal(await page.locator('#command-results').textContent(),'등록된 명령 없음');
await page.locator('#command-search').fill('이동평균');await page.locator('#command-results').getByText('지표 · SMA 이동평균선').tap();
assert(await page.evaluate(()=>QTChart.getChart().getIndicators({name:'QT_NATIVE_MA'})[0].calcParams.includes(120)),'re-added SMA must be visible');await page.locator('#preset-name').fill('장기 추세');await page.locator('#preset-save').tap();
await page.locator('[aria-label="SMA 120 표시 전환"]').first().tap();
await page.locator('#preset-list').getByText('적용',{exact:true}).tap();assert.equal(await page.evaluate(()=>getData().state.revision),rev+1);
assert(await page.evaluate(()=>QTChart.getChart().getIndicators({name:'QT_NATIVE_MA'})[0].calcParams.includes(120)));
await page.reload();await wait(rev+1);await page.locator('[data-panel=indicators]').tap();assert((await page.locator('#preset-list').textContent()).includes('장기 추세'));
console.log('PASS deterministic command search / no trade action / local preset persistence and no server mutation');

if(process.env.QT_STUDY_BACKEND==='1'){
await page.locator('#study-type').selectOption('RSI');await page.locator('#study-period').fill('14');await page.locator('#study-add').tap();await wait(rev+2);
await page.locator('#study-type').selectOption('EMA');await page.locator('#study-period').fill('20');await page.locator('#study-add').tap();await wait(rev+3);
await page.locator('#study-type').selectOption('CUSTOM');await page.locator('#study-label').fill('EMA-SMA');await page.locator('#study-add').tap();await wait(rev+4);
await page.waitForFunction(()=>QTChart.getChart().getIndicators({name:'QT_STUDY_panel'}).length===2&&QTChart.getChart().getIndicators({name:'QT_STUDY_price'}).length===1);
await page.waitForFunction(()=>Object.entries(getData().studies).every(([k,v])=>{const i=QTChart.getChart().getIndicators({id:'qt_study_'+k})[0];return i?.result?.length===getData().snapshot.bars.length&&Object.entries(v.series).every(([name,a])=>a.every((x,j)=>x===null?i.result[j][name]===undefined:i.result[j][name]===x))}));
const savedStudies=await page.evaluate(()=>getData());await page.reload();await wait(rev+4);assert.deepEqual(await page.evaluate(()=>getData()),savedStudies);
await page.locator('[data-panel=indicators]').tap();const key=await page.evaluate(()=>Object.keys(getData().studies).find(k=>getData().state.studies[k].spec.name==='RSI'));const row=page.locator('[data-study-id="'+key+'"]');await row.getByRole('button',{name:'RSI 14 · 보조 표시 전환'}).tap();assert.equal(await page.evaluate(()=>getData().state.revision),rev+4);await row.getByRole('button',{name:'RSI 14 · 보조 삭제'}).tap();await wait(rev+5);assert(!await page.evaluate(k=>Object.hasOwn(getData().studies,k),key));console.log('PASS canonical multi-pane, custom expression parity, persistence and hide/remove');
}else{assert(!await page.locator('#study-builder').isVisible());console.log('PASS study capability locked on legacy backend')}


assert.deepEqual(errors,[]);
assert.equal((await fetch(base+'/new',{method:'POST',body:'{}'})).status,403);console.log('PASS denied unauthenticated mutation');await page.screenshot({path:'mobile-native.png',fullPage:true});}finally{if(browser)await browser.close();await stop();fs.rmSync(dir,{recursive:true,force:true});}})().catch(e=>{console.error(e);process.exit(1)});
