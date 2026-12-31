import assert from "node:assert/strict";
import {IDS,urlFor,parse,describe,fetchSnapshot} from "./electronic_components_m3.mjs";
const vintage="2026-11-24",ds=["2025-06-01","2025-09-01","2026-06-01","2026-09-01"],vals=[[90,100,110,120],[180,200,200,210],[100,100,100,105]],csv=(id,i)=>Buffer.from("observation_date,"+id+"_20261124\n"+ds.map((d,j)=>d+","+vals[i][j]).join("\n")+"\n");
const pair=IDS.map((id,i)=>parse(csv(id,i),id,vintage));let count=0;
async function test(name,f){await f();count++;console.log("PASS "+name)}
await test("scope and period exact",()=>{let a=describe(pair);assert.equal(a.period,"2026-09");assert.equal(a.scope,"US_OTHER_ELECTRONIC_COMPONENTS_NOT_SEMICONDUCTOR_ONLY");assert.equal(a.inventoryToShipments,2);assert.equal(a.ordersToShipments,120/105);assert.equal(a.inventoryToShipmentsYoYDelta,0);assert.ok(!("phase" in a))});
await test("archive floor and allowlist",()=>{assert.throws(()=>urlFor(IDS[0],"2010-01-01"));assert.throws(()=>urlFor("IPG3344S",vintage));assert.equal(new URL(urlFor(IDS[0],vintage)).searchParams.get("coed"),"2026-10-01")});
await test("vintage header required",()=>assert.throws(()=>parse(Buffer.from(csv(IDS[0],0).toString().replace("_20261124","")),IDS[0],vintage)));
await test("future row rejected",()=>assert.throws(()=>parse(Buffer.concat([csv(IDS[0],0),Buffer.from("2026-11-01,1\n")]),IDS[0],vintage)));
await test("mixed vintage blocked",()=>assert.throws(()=>describe([pair[0],pair[1],{...pair[2],vintage:"2026-11-01"}])));
await test("missing exact period blocks",()=>{let p=parse(Buffer.from(csv(IDS[0],0).toString().replace("2025-06-01,90","2025-06-01,.")),IDS[0],vintage);assert.equal(describe([p,pair[1],pair[2]]).reason,"EXACT_PERIOD_MISSING")});
await test("stale data blocked",()=>assert.equal(describe(pair.map(x=>({...x,vintage:"2027-06-01"}))).reason,"STALE_OR_MISALIGNED"));
await test("no zero denominator",()=>assert.throws(()=>parse(Buffer.from(csv(IDS[2],2).toString().replace("2026-09-01,105","2026-09-01,0")),IDS[2],vintage)));
await test("HTTP and MIME guards",async()=>{await assert.rejects(()=>fetchSnapshot(IDS[0],vintage,async()=>new Response("x",{status:429})),/HTTP_429/);await assert.rejects(()=>fetchSnapshot(IDS[0],vintage,async()=>new Response("x",{headers:{"content-type":"text/html"}})),/UNEXPECTED_CONTENT_TYPE/)});
await test("mock fetch exact data",async()=>{let x=await fetchSnapshot(IDS[0],vintage,async(u,o)=>{assert.equal(o.redirect,"error");return new Response(csv(IDS[0],0),{headers:{"content-type":"text/csv"}})});assert.equal(x.sha256,pair[0].sha256)});
console.log(JSON.stringify({assertions:count,status:"SYNTHETIC_ONLY"}));
