import w from "./src/index.js";
import { createHmac } from "crypto";
const calls=[]; globalThis.fetch=async(u,o)=>{calls.push({u,o});return new Response("ok")};
const env={ROUTINE_URL:"https://x/y",ROUTINE_WEBHOOK_SECRET:"S",RELAY_PATH_SECRET:"P",NOTION_VERIFICATION_TOKEN:"T",DATA_SOURCE_ID:"00000000-0000-0000-0000-000000000000"};
const ctx={waitUntil:p=>p};
const mk=(b,sig,path="/n/P")=>new Request("https://r"+path,{method:"POST",body:b,headers:{"X-Notion-Signature":sig||""}});
const ev=JSON.stringify({id:"1",type:"page.created",entity:{id:"pg"},data:{parent:{id:"db",data_source_id:"00000000-0000-0000-0000-000000000000"}}});
const sig="sha256="+createHmac("sha256","T").update(ev).digest("hex");
const r=[];
r.push((await w.fetch(mk(ev,sig),env,ctx)).status, calls.length);           // 200,1
r.push((await w.fetch(mk(ev,"bad"),env,ctx)).status);                        // 401
r.push((await w.fetch(mk(ev,sig,"/n/X"),env,ctx)).status);                   // 404
const other=JSON.stringify({id:"2",type:"page.created",data:{parent:{id:"zzz"}}});
r.push((await w.fetch(mk(other,"sha256="+createHmac("sha256","T").update(other).digest("hex")),env,ctx)).status, calls.length); // 200,1
r.push((await w.fetch(mk('{"verification_token":"abc"}'),env,ctx)).status, calls.length); // 200,2
console.log(r.join(" "), calls[0].o.headers.Authorization);
