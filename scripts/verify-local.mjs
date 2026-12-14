// Offline smoke check: executes the actual Postman scripts with a tiny pm-compatible
// test adapter and sends real HTTP requests to the compiled Kotlin service.
// This is NOT Newman, and the output is NOT a CI/Allure/JaCoCo result.
// Requires Node 18+ and a precompiled JAR: node scripts/verify-local.mjs /path/to/tasks-api-demo.jar
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { fileURLToPath } from 'node:url';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import assert from 'node:assert/strict';
import vm from 'node:vm';
const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const jar = path.resolve(process.argv[2] || path.join(root, 'target/tasks-api.jar'));
const collection = JSON.parse(fs.readFileSync(path.join(root, 'tasks.postman_collection.json')));
const cases = JSON.parse(fs.readFileSync(path.join(root, 'data/cases.json')));
const manifest = JSON.parse(fs.readFileSync(path.join(root, 'data/manifest.json')));
const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'kotlin-smoke-'));
const baseUrl = 'http://127.0.0.1:13000';
let count=0, failed=0, requests=0;
const sleep = ms => new Promise(r=>setTimeout(r,ms));
function executeScripts(item, listen, pm){
  for(const event of item.event.filter(e=>e.listen===listen)) vm.runInNewContext(event.script.exec.join('\n'),{pm},{timeout:2000});
}
try {
 for(let run=1;run<=3;run++){
  const child=spawn('java',['-jar',jar],{env:{...process.env,API_PORT:'13000'},stdio:['ignore','pipe','pipe']});
  let logs='';child.stdout.on('data',d=>logs+=d);child.stderr.on('data',d=>logs+=d);
  try {
   let ready=false;
   for(let i=0;i<80;i++) {if(child.exitCode!==null)break;if(logs.includes('API: http://127.0.0.1:13000/tasks')){ready=true;break;}await sleep(100);}
   assert(ready, 'Server did not start: '+logs);
   const locals=new Map();const executions=[];const failures=[];const started=Date.now();
   for(const [iteration,row] of cases.entries()){
    for(const item of collection.item){
     let response;const assertions=[];
     const pm={variables:{get:k=>locals.get(k),set:(k,v)=>locals.set(k,String(v))},iterationData:{get:k=>row[k]},expect:v=>({to:{eql:expected=>assert.deepEqual(v,expected)}}),test:(name,fn)=>{count++;try{fn();assertions.push({assertion:name});}catch(err){failed++;assertions.push({assertion:name,error:{message:String(err.message)}});failures.push({error:{message:String(err.message)}});console.error(run,row.case,item.name,name,err.message);}}};
     executeScripts(item,'prerequest',pm);
     const substitute=s=>s.replace(/\{\{([^}]+)\}\}/g,(_,k)=>k==='baseUrl'?baseUrl:String(locals.get(k)));
     const start=Date.now();
     response=await fetch(substitute(item.request.url.raw),{method:item.request.method,headers:Object.fromEntries(item.request.header.map(h=>[h.key,h.value])),...(item.request.body?{body:substitute(item.request.body.raw)}:{})});
     const text=await response.text();requests++;
     pm.response={code:response.status,text:()=>text,json:()=>JSON.parse(text),headers:{get:k=>response.headers.get(k)},to:{have:{status:code=>assert.equal(response.status,code)}}};
     executeScripts(item,'test',pm);
     assert.deepEqual(assertions.map(a=>a.assertion),manifest.find(m=>m.id===item.id).assertions);
     executions.push({cursor:{iteration},item:{id:item.id,name:item.name},response:{code:response.status,responseTime:Date.now()-start},assertions});
    }
   }
   // This schema is only for local testing of the converter, not a real Newman report.
   fs.writeFileSync(path.join(temp,`newman-${run}.json`),JSON.stringify({run:{executions,failures,timings:{started,completed:Date.now()}}}));
   fs.writeFileSync(path.join(temp,`exit-${run}.txt`),String(failures.length?1:0));
   const baseline=await(await fetch(baseUrl+'/tasks')).json();assert.equal(baseline.length,1,'Cleanup must restore original state');
   console.log(`Offline smoke run ${run}: ${executions.length} real HTTP requests, ${executions.reduce((a,e)=>a+e.assertions.length,0)} assertions, ${failures.length} failures; clean state restored.`);
  } finally {child.kill('SIGTERM');if(child.exitCode===null&&child.signalCode===null)await once(child,'exit');}
 }
 console.log(`Total: ${requests} actual HTTP requests, ${count} checks, ${failed} failures.`);
 console.log(`Temporary converter fixture (NOT Newman): ${temp}`);
 process.exitCode=failed?1:0;
} catch(err){console.error(err);process.exitCode=1;}
