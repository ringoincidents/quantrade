// Independent adjacent-industry context: Census M3, NOT semiconductor-specific orders.
import {createHash} from "node:crypto";
import {periodNumber,periodLabel} from "./industry_activity.mjs";
const IDS=["A34HNO","A34HTI","A34HVS"],FIRST="2011-06-24";
const day=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
const hash=b=>createHash("sha256").update(b).digest("hex");
function urlFor(id,vintage){
 if(!IDS.includes(id)||!day(vintage)||vintage<FIRST)throw Error("UNSUPPORTED_VINTAGE");
 const n=periodNumber(vintage.slice(0,7),"M"),u=new URL("https://alfred.stlouisfed.org/graph/alfredgraph.csv");
 for(const [k,v] of Object.entries({id,vintage_date:vintage,revision_date:vintage,cosd:periodLabel(n-24,"M")+"-01",coed:periodLabel(n-1,"M")+"-01"}))u.searchParams.set(k,v);
 return u.toString();
}
function parse(bytes,id,vintage){
 urlFor(id,vintage);const lines=Buffer.from(bytes).toString("utf8").replace(/^\uFEFF/,"").trimEnd().split(/\r?\n/),header=lines.shift()?.split(",");
 if(header?.length!==2||!["observation_date","DATE"].includes(header[0])||header[1]!==id+"_"+vintage.replaceAll("-",""))throw Error("VINTAGE_HEADER_MISMATCH");
 const rows=[],missing=[];let previous="";
 const n=periodNumber(vintage.slice(0,7),"M");
 for(const l of lines){const a=l.split(",");if(a.length!==2)throw Error("INVALID_ROW");const [d,v]=a;
  if(!day(d)||!d.endsWith("-01")||d<=previous)throw Error("INVALID_DATE");
  const m=periodNumber(d.slice(0,7),"M");if(m>=n||m<n-24)throw Error("OUTSIDE_REQUESTED_WINDOW");previous=d;
  if(v==="."||v===""){missing.push(d.slice(0,7));continue}
  if(!/^\d+(\.\d+)?$/.test(v)||!Number.isFinite(+v)||+v<=0)throw Error("INVALID_VALUE");
  rows.push({period:d.slice(0,7),value:+v});
 }
 if(!rows.length)throw Error("NO_OBSERVATIONS");
 return {id,vintage,sha256:hash(bytes),rows,missing};
}
function describe(snapshots){
 if(snapshots.length!==3||snapshots.some((s,i)=>s.id!==IDS[i]||s.vintage!==snapshots[0].vintage))throw Error("COMMON_VINTAGE_REQUIRED");
 const maps=snapshots.map(s=>new Map(s.rows.map(r=>[periodNumber(r.period,"M"),r.value]))),latest=maps.map(m=>Math.max(...m.keys())),n=Math.min(...latest),vintage=snapshots[0].vintage,cutoff=new Date(Date.parse(vintage)+2*86400000).toISOString();
 if(periodNumber(cutoff.slice(0,7),"M")-n>4||Math.max(...latest)-n>1)return {status:"BLOCKED",reason:"STALE_OR_MISALIGNED"};
 const p=[n,n-12,n-3,n-15],values=maps.map(m=>p.map(i=>m.get(i)));
 if(values.some(a=>a.some(v=>!Number.isFinite(v)||v<=0)))return {status:"BLOCKED",reason:"EXACT_PERIOD_MISSING"};
 const [o,i,s]=values,g=(a,b)=>100*(a/b-1),growth=values.map(v=>g(v[0],v[1])),acceleration=values.map((v,j)=>growth[j]-g(v[2],v[3]));
 const ratios=p.map((_,j)=>({inventoryToShipments:i[j]/s[j],ordersToShipments:o[j]/s[j]}));
 return {status:"SOURCE_PREVIEW_NOT_VERIFIED",scope:"US_OTHER_ELECTRONIC_COMPONENTS_NOT_SEMICONDUCTOR_ONLY",period:periodLabel(n,"M"),asOf:cutoff,metrics:IDS.map((id,j)=>({id,growth:growth[j],acceleration:acceleration[j]})),inventoryToShipments:ratios[0].inventoryToShipments,inventoryToShipmentsYoYDelta:ratios[0].inventoryToShipments-ratios[1].inventoryToShipments,ordersToShipments:ratios[0].ordersToShipments,ordersToShipmentsYoYDelta:ratios[0].ordersToShipments-ratios[1].ordersToShipments,limitations:["Nominal dollars, seasonally adjusted; inventory/shipments is a stock-flow ratio, not company inventory turnover or days inventory.","Orders/shipments is not semiconductor book-to-bill, not necessarily matched orders or a forecast.","No combined cycle label, score, or trading authority."]};
}
async function fetchSnapshot(id,vintage,fetcher=fetch){
 const response=await fetcher(urlFor(id,vintage),{redirect:"error",signal:AbortSignal.timeout(12000),headers:{"Accept":"text/csv","User-Agent":"QuanTrade-research-source-probe/0.1"}});
 if(response.status!==200)throw Error("HTTP_"+response.status);
 if(!/^(text\/csv|application\/(csv|octet-stream)|text\/plain)(;|$)/i.test(response.headers.get("content-type")??""))throw Error("UNEXPECTED_CONTENT_TYPE");
 const reader=response.body?.getReader();if(!reader)throw Error("EMPTY_BODY");
 const chunks=[];let size=0;
 try{while(true){const {done,value}=await reader.read();if(done)break;size+=value.length;if(size>262144)throw Error("BODY_TOO_LARGE");chunks.push(Buffer.from(value))}}finally{await reader.cancel().catch(()=>{})}
 return parse(Buffer.concat(chunks),id,vintage);
}
export {IDS,urlFor,parse,describe,fetchSnapshot};
