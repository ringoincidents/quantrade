import {IDS,fetchSnapshot,describe} from "./electronic_components_m3.mjs";
const dates=["2023-12-29","2025-12-31","2026-11-24"],results=[];let stop=false;
for(const vintage of dates){const snapshots=[],sources=[];for(const id of IDS){if(stop){sources.push({id,status:"BLOCKED",reason:"PROVIDER_STOP"});continue}
 try{const s=await fetchSnapshot(id,vintage);snapshots.push(s);sources.push({id,status:"PASS_SCHEMA",rows:s.rows.length,missing:s.missing.length,first:s.rows[0].period,last:s.rows.at(-1).period,sha256:s.sha256})}
 catch(e){let msg=String(e?.message??"");const reason=/^(HTTP_\d{3}|VINTAGE_HEADER_MISMATCH|INVALID_ROW|INVALID_DATE|OUTSIDE_REQUESTED_WINDOW|INVALID_VALUE|NO_OBSERVATIONS|BODY_TOO_LARGE|UNEXPECTED_CONTENT_TYPE|EMPTY_BODY)$/.test(msg)?msg:"TRANSPORT_OR_PARSE_ERROR";sources.push({id,status:"BLOCKED",reason});if(["HTTP_401","HTTP_403","HTTP_429"].includes(reason))stop=true}}
 results.push({vintage,sources,context:snapshots.length===3?describe(snapshots):{status:"BLOCKED",reason:"INCOMPLETE_TRIPLE"}})}
console.log(JSON.stringify({status:"SOURCE_FEASIBILITY_ONLY",results},null,2));if(results.some(r=>r.sources.some(s=>s.status!=="PASS_SCHEMA")))process.exitCode=2;
