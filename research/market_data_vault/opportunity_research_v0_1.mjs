// Offline research candidate, not production. No automatic trade or G0 approval.
// Caller must verify sessions, source rights, corporate actions, true availability and input vintages.
function indicators(bars, asof, inputs={}) {
 const finite=x=>typeof x==="number"&&Number.isFinite(x);
 const mean=a=>a.reduce((s,x)=>s+x,0)/a.length;
 const date=x=>typeof x==="string"&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(x)&&Number.isFinite(Date.parse(x));
 if(!date(asof)||!Array.isArray(bars))throw Error("invalid cutoff");
 let last=-Infinity; const b=[];
 for(const x of bars){if(!date(x.closedAt)||!date(x.availableAt)||Date.parse(x.closedAt)<=last||Date.parse(x.availableAt)<Date.parse(x.closedAt))throw Error("invalid time/order");last=Date.parse(x.closedAt);if(last>Date.parse(asof))break;if(Date.parse(x.availableAt)>Date.parse(asof))throw Error("missing as-of bar");if(![x.o,x.h,x.l,x.c,x.v].every(finite)||Math.min(x.o,x.h,x.l,x.c)<=0||x.v<0||x.l>Math.min(x.o,x.c)||x.h<Math.max(x.o,x.c))throw Error("invalid OHLCV");b.push(x);}
 const n=b.length, z=b[n-1], c=b.map(x=>x.c);const prior=k=>b.slice(n-k-1,n-1); const ma=(k,end=n)=>end>=k?mean(c.slice(end-k,end)):null;
 const result={version:"QT-OC-v0.1",mode:"RESEARCH_ONLY",count:n,TRS:null,APS:null,MGE:null,FTD:null,CIS:null};
 if(n>=15){const tr=b.slice(-14).map((x,i)=>Math.max(x.h-x.l,Math.abs(x.h-b[n-15+i].c),Math.abs(x.l-b[n-15+i].c)));const a=mean(tr);if(a>0){const hi=Math.max(...prior(5).map(x=>x.h));result.TRS={breakoutATR:(z.c-hi)/a,slope5ATR:(ma(5)-ma(5,n-3))/a,atrMethod:"SMA_TR_14",atr:a};}}
 if(n>=6){const p=prior(5),v=mean(p.map(x=>x.v)),span=z.h-z.l;if(v>0&&span>0){const wick=(Math.min(z.o,z.c)-z.l)/span;result.APS={newLow:z.l<Math.min(...p.map(x=>x.l)),wick,closeLocation:(z.c-z.l)/span,volumeRatio:z.v/v,absorption:wick*Math.log1p(z.v/v)};}}
 if(n>=23){const width=end=>{const m=[5,10,20].map(k=>ma(k,end));return (Math.max(...m)-Math.min(...m))/mean(m)};result.MGE={width:width(n),delta3:width(n)-width(n-3),ordered:ma(5)>ma(10)&&ma(10)>ma(20),windows:[5,10,20]};}
 const valid=e=>e&&date(e.availableAt)&&Date.parse(e.availableAt)<=Date.parse(asof)&&typeof e.source==="string"&&e.source.trim()&&typeof e.series==="string"&&e.series.trim();
 const f=inputs.fundamental;if(n>=21&&valid(f)&&finite(f.growth)&&f.growth>-1){const ret=z.c/c[n-21]-1;result.FTD={growth:f.growth,priceReturn20:ret,divergence:f.growth-ret,series:f.series,source:f.source};}
 const e=inputs.catalyst;if(valid(e)&&valid(e.previous)&&e.series===e.previous.series&&Date.parse(e.previous.availableAt)<Date.parse(e.availableAt)&&finite(e.value)&&finite(e.previous.value)&&e.previous.value!==0)result.CIS={revision:(e.value-e.previous.value)/Math.abs(e.previous.value),series:e.series,source:e.source,availableAt:e.availableAt};
 return result;
}
function replay(bars,{horizon=3,cost=0.003}={}) {
 if(!Number.isInteger(horizon)||horizon<1||!Number.isFinite(cost)||cost<0||cost>=1)throw Error("invalid replay settings");
 const rows=[];for(let i=0;i<bars.length;i++){const x=indicators(bars.slice(0,i+1),bars[i].availableAt);const rules={TRS:x.TRS&&x.TRS.breakoutATR>0&&x.TRS.slope5ATR>0,APS:x.APS&&x.APS.newLow&&x.APS.wick>=.5&&x.APS.volumeRatio>=2,MGE:x.MGE&&x.MGE.delta3>0&&x.MGE.ordered};for(const [rule,signal] of Object.entries(rules)){if(signal!==true)continue;const entry=bars[i+1],exit=bars[i+horizon];const eligible=entry&&exit&&Date.parse(entry.closedAt)>Date.parse(bars[i].availableAt)&&Date.parse(entry.openAt)>Date.parse(bars[i].availableAt);rows.push({rule,date:bars[i].closedAt.slice(0,10),gross:eligible?exit.c/entry.o-1:null,net:eligible?exit.c/entry.o-1-cost:null,mae:eligible?Math.min(...bars.slice(i+1,i+horizon+1).map(b=>b.l))/entry.o-1:null});}}
 return rows;
}
function selfTest(){
 let k=0;const ok=(x,name)=>{if(!x)throw Error(name);k++};const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
 const b=Array.from({length:30},(_,i)=>{const d=new Date(Date.UTC(2020,0,i+1)).toISOString().slice(0,10),c=100+i;return {openAt:d+"T00:00:00Z",closedAt:d+"T06:30:00Z",availableAt:d+"T06:31:00Z",o:c-.5,h:c+.5,l:c-1,c,v:100}});
 const as=b[24].availableAt, x=indicators(b,as);ok(eq(x,indicators(b.slice(0,25),as)),"prefix invariance");ok(x.count===25,"cutoff");
 ok(indicators(b.slice(0,4),b[3].availableAt).TRS===null,"TRS warmup");ok(indicators(b.slice(0,22),b[21].availableAt).MGE===null,"MGE warmup");
 const scaled=b.map(y=>({...y,o:y.o*10,h:y.h*10,l:y.l*10,c:y.c*10,v:y.v*2}));const y=indicators(scaled,as);ok(Math.abs(x.TRS.breakoutATR-y.TRS.breakoutATR)<1e-9,"TRS scale");ok(Math.abs(x.APS.absorption-y.APS.absorption)<1e-9,"APS scale");ok(Math.abs(x.MGE.width-y.MGE.width)<1e-9,"MGE scale");
 const flat=b.map(z=>({...z,o:100,h:100,l:100,c:100,v:0}));const q=indicators(flat,as);ok(q.TRS===null&&q.APS===null,"zero denominators");ok(q.MGE.width===0,"flat width");
 const f={growth:.2,availableAt:b[25].availableAt,source:"fixture",series:"YoY operating profit"};ok(indicators(b,as,{fundamental:f}).FTD===null,"future fundamental");ok(indicators(b,b[25].availableAt,{fundamental:f}).FTD!==null,"available fundamental");
 const prev={value:100,availableAt:b[1].availableAt,source:"fixture",series:"FY operating profit"};const e={value:150,availableAt:b[25].availableAt,source:"fixture",series:prev.series,previous:prev};ok(indicators(b,as,{catalyst:e}).CIS===null,"future event");ok(indicators(b,b[25].availableAt,{catalyst:e}).CIS.revision===.5,"revision");ok(indicators(b,b[25].availableAt,{catalyst:{...e,series:"different"}}).CIS===null,"different metric");
 let threw=false;try{indicators([b[0],b[0]],as)}catch{threw=true}ok(threw,"duplicate");
 threw=false;try{indicators([{...b[0],l:999}],as)}catch{threw=true}ok(threw,"invalid OHLC");
 const r=replay(b);ok(r.some(z=>z.gross===null),"right censor");ok(r.some(z=>z.gross!==null&&Math.abs(z.gross-z.net-.003)<1e-10),"cost");return k;
}
export {indicators,replay,selfTest};
