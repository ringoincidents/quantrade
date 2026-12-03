// Research only: no permission, calendar, rights or execution attestation.
function studySnapshot({asof,asset,quote,target,events=[],sales=[],sessions=[],opportunities=[]}){
 const stamp=x=>typeof x==="string"&&/(Z|[+-]\d\d:\d\d)$/.test(x)&&Number.isFinite(Date.parse(x))?Date.parse(x):NaN;
 const now=stamp(asof),num=x=>typeof x==="number"&&Number.isFinite(x);
 if(!Number.isFinite(now)||typeof asset!=="string"||!asset)throw Error("invalid snapshot");
 const known=x=>x&&x.asset===asset&&typeof x.source==="string"&&x.source.trim()&&stamp(x.availableAt)<=now;
 let proximity=null;
 if(known(quote)&&known(target)&&quote.currency===target.currency&&num(quote.price)&&quote.price>0&&num(target.entry)&&target.entry>0&&stamp(target.expiresAt)>now&&stamp(quote.availableAt)>=stamp(target.availableAt)&&stamp(quote.expiresAt)>now)proximity={distance:quote.price/target.entry-1,bands:[0,.02,.05,.1].filter(x=>quote.price/target.entry-1<=x),reviewOnly:true};
 const visible=events.filter(known);
 const guidance=visible.filter(e=>e.type==="GUIDANCE"&&num(e.current)&&num(e.next)&&e.current>0&&e.next>=0&&typeof e.metric==="string"&&e.currentPeriod!==e.nextPeriod).map(e=>({growth:e.next/e.current-1,metric:e.metric,currentPeriod:e.currentPeriod,nextPeriod:e.nextPeriod,kind:"FORWARD_GROWTH_NOT_REVISION"}));
 const buybacks=visible.filter(e=>e.type==="BUYBACK"&&num(e.amount)&&e.amount>0&&num(e.marketCap)&&e.marketCap>0&&e.currency===e.marketCapCurrency&&stamp(e.marketCapAvailableAt)<=stamp(e.availableAt)).map(e=>({sizeFraction:e.amount/e.marketCap,status:e.status||"ANNOUNCED",eventId:e.id}));
 const ir=visible.filter(e=>e.type==="IR_NOTICE"&&stamp(e.scheduledAt)>now).map(e=>({id:e.id,scheduledAt:e.scheduledAt,action:"WATCH_ONLY"}));
 let prior=-Infinity;for(const s of sessions){if(!Number.isFinite(stamp(s))||stamp(s)<=prior||stamp(s)>now)throw Error("invalid session list");prior=stamp(s);}
 const watch=sales.filter(known).filter(s=>stamp(s.executedAt)<=stamp(s.availableAt)).map(s=>({id:s.id,age:sessions.filter(t=>stamp(t)>stamp(s.executedAt)).length})).filter(s=>s.age<=60);
 const ledger=opportunities.filter(known).map(o=>{const valid=stamp(o.entryAt)>stamp(o.decisionAt)&&stamp(o.exitAt)>=stamp(o.entryAt)&&stamp(o.exitAt)<=stamp(o.availableAt)&&num(o.entry)&&o.entry>0&&num(o.exit)&&o.exit>0&&num(o.cost)&&o.cost>=0&&o.cost<1&&num(o.benchmarkReturn);return {id:o.id,netExcess:valid?o.exit/o.entry-1-o.cost-o.benchmarkReturn:null,mode:"COUNTERFACTUAL_NOT_PNL"};});
 return {mode:"RESEARCH_ONLY",proximity,guidance,buybacks,ir,watch,ledger,action:"NO_ACTION"};
}
function studyTest(){
 let n=0;const ok=(v,s)=>{if(!v)throw Error(s);n++};const t=d=>`2026-11-${String(d).padStart(2,"0")}T06:30:00Z`,a="TEST",base={asset:a,source:"synthetic",availableAt:t(10)},arg={asof:t(20),asset:a};
 const target={...base,currency:"KRW",entry:100,expiresAt:t(25)},quote={...base,currency:"KRW",price:104,availableAt:t(20),expiresAt:t(21)};
 ok(studySnapshot({...arg,target,quote}).proximity.bands.length===2,"proximity");ok(studySnapshot({...arg,target,quote:{...quote,currency:"USD"}}).proximity===null,"currency");ok(studySnapshot({...arg,target,quote:{...quote,expiresAt:t(19)}}).proximity===null,"stale");
 const g={...base,type:"GUIDANCE",current:100,next:200,metric:"OP",currentPeriod:"2026",nextPeriod:"2027"};ok(studySnapshot({...arg,events:[g]}).guidance[0].growth===1,"growth");ok(studySnapshot({...arg,events:[{...g,availableAt:t(21)}]}).guidance.length===0,"future event");
 const bb={...base,type:"BUYBACK",amount:2,marketCap:100,currency:"KRW",marketCapCurrency:"KRW",marketCapAvailableAt:t(9)};ok(studySnapshot({...arg,events:[bb]}).buybacks[0].sizeFraction===.02,"buyback size");
 ok(studySnapshot({...arg,events:[{...bb,marketCapAvailableAt:t(11)}]}).buybacks.length===0,"future cap");const ir={...base,type:"IR_NOTICE",scheduledAt:t(22)};ok(studySnapshot({...arg,events:[ir]}).ir.length===1,"IR watch");ok(studySnapshot({...arg,events:[{...ir,scheduledAt:t(19)}]}).ir.length===0,"IR expired");
 const s={...base,executedAt:t(10),id:"s"};ok(studySnapshot({...arg,sales:[s],sessions:[t(10),t(11),t(12)]}).watch[0].age===2,"sale age");
 const o={...base,availableAt:t(20),decisionAt:t(10),entryAt:t(11),exitAt:t(12),entry:100,exit:95,cost:.003,benchmarkReturn:.01};ok(Math.abs(studySnapshot({...arg,opportunities:[o]}).ledger[0].netExcess+.063)<1e-9,"negative opportunity");ok(studySnapshot({...arg,opportunities:[{...o,entryAt:t(10)}]}).ledger[0].netExcess===null,"no same timestamp fill");ok(studySnapshot({...arg,events:[{...g,asset:"OTHER"}]}).guidance.length===0,"identity");return n;
}
export {studySnapshot,studyTest};
