"use strict";
const $=id=>document.getElementById(id), el=(tag,cls,txt)=>{const x=document.createElement(tag);if(cls)x.className=cls;if(txt!==undefined)x.textContent=txt;return x};
const titles={operational:"Operational",degraded:"Degraded",down:"Down",unknown:"Unknown"};
const stateClass=s=>s==="operational"?"healthy":s;
const num=n=>n==null?"—":Number(n).toLocaleString("en-US",{maximumFractionDigits:1});
const clock=t=>t?new Date(t).toISOString().slice(11,19)+" UTC":"—";
let data=null,busy=false,selected="",isDemo=document.documentElement.dataset.demo==="true"||location.protocol==="file:";
const now=()=>new Date().toISOString();
function sample(s,ts,observation,latency,detail){return {checked_at:ts,healthy:observation!=="down"?1:0,observation,latency_ms:latency,detail};}
function summarizeService(s,window){
 const history=s.history.slice(-window),healthy=history.filter(h=>h.healthy),last=history.at(-1),lat=healthy.map(h=>h.latency_ms).sort((a,b)=>a-b);
 return {...s,history,checked_at:last?.checked_at||null,latency_ms:last?.latency_ms??null,detail:last?.detail||"Awaiting checks",uptime_pct:history.length?100*healthy.length/history.length:null,p95_ms:lat.length?lat[Math.ceil(lat.length*.95)-1]:null};
}
function initDemo(){
 const definitions=[["Employee directory","Identity & workplace","HTTP",500,85],["IT support portal","Business technology","HTTP",500,105],["Directory network path","Network connectivity","TCP",150,16]];
 const base=Date.now()-600000;
 const services=definitions.map(([service,category,check_type,warn_ms,baseline],j)=>({service,category,check_type,warn_ms,state:"operational",history:Array.from({length:60},(_,i)=>sample(service,new Date(base+i*10000).toISOString(),"operational",baseline+Math.round(Math.sin(i*1.9+j)*baseline*.22),check_type==="TCP"?"TCP connection successful":"HTTP 200"))}));
 for(let i=27;i<32;i++){services[1].history[i]=sample("",services[1].history[i].checked_at,"degraded",710+i,"HTTP 200");}
 return {services,incidents:[{id:1,service:"IT support portal",severity:"degraded",opened_at:services[1].history[28].checked_at,closed_at:services[1].history[33].checked_at,detail:"Elevated response latency"}],generated_at:now()};
}
let demo=initDemo();
function drill(observation){
 const s=demo.services[0],t=now(),lat=observation==="degraded"?860:observation==="down"?12:82,detail=observation==="down"?"HTTP 503":"HTTP 200";
 for(let i=0;i<2;i++)s.history.push(sample(s.service,new Date(Date.now()+i).toISOString(),observation,lat,detail));
 const open=demo.incidents.find(i=>i.service===s.service&&!i.closed_at);
 if(observation==="operational"&&open)open.closed_at=t;
 else if(observation!=="operational"&&!open)demo.incidents.unshift({id:Date.now(),service:s.service,severity:observation,opened_at:t,closed_at:null,detail:observation==="degraded"?"Elevated response latency":detail});
 else if(open&&observation==="down")open.severity="down";
 s.state=observation;update();
}
function metric(label,value,note,cls=""){const d=el("article","metric");d.append(el("label","",label),el("strong",cls,value),el("small","",note));return d;}
function pill(state){return el("span","tag "+state,titles[state]||state);}
function duration(start,end){
 const sec=Math.max(0,Math.round((new Date(end)-new Date(start))/1000));
 return sec<60?sec+"s":Math.floor(sec/60)+"m "+sec%60+"s";
}
function renderObjectives(services){
 const box=$("objectiveRows");box.replaceChildren();
 for(const s of services){
  const total=s.history.length,failed=s.history.filter(h=>!h.healthy).length,allowed=Math.floor(total*.005);
  const item=el("div","objective-card");
  item.append(el("b","",s.service),el("strong",total&&failed>allowed?"badText":"goodText",total?s.uptime_pct.toFixed(2)+"%":"—"),el("small","",total?failed+" failed / "+total+" checks · "+allowed+" allowed at target":"Awaiting samples"),el("span","tag "+(!total?"unknown":failed>allowed?"down":"operational"),!total?"No data":failed>allowed?"Below objective":"Meets objective"));
  box.append(item);
 }
}
function render(){
 const services=data.services,incidents=data.incidents,operational=services.filter(s=>s.state==="operational").length,open=incidents.filter(i=>!i.closed_at).length;
 const history=services.flatMap(s=>s.history),ratio=history.length?100*history.reduce((s,h)=>s+(h.healthy?1:0),0)/history.length:null;
 $("metrics").replaceChildren(metric("Monitored services",services.length,"Corporate IT service inventory"),metric("Operational",operational+"/"+services.length,"Confirmed monitoring states",operational===services.length?"goodText":"badText"),metric("Observed availability",ratio===null?"—":ratio.toFixed(1)+"%","Successful probes in selected window"),metric("Open incidents",open,open?"Requires triage":"No active incident",open?"badText":"goodText"));
 $("updated").textContent="Last updated "+clock(data.generated_at);
 const health=$("healthRows"),latency=$("latencyRows");health.replaceChildren();latency.replaceChildren();const maximum=Math.max(1,...services.map(s=>s.p95_ms||0));
 for(const s of services){
  const row=el("div","healthrow"),head=el("div","healthhead"),strip=el("div","strip");head.append(el("span","",s.service),el("span","",s.uptime_pct==null?"—":s.uptime_pct.toFixed(1)+"%"));
  const window=Number($("window").value);for(let i=s.history.length;i<window;i++){const b=el("i","unknown");b.title="No sample";strip.append(b);}
  for(const h of s.history){const b=el("i",stateClass(h.observation));b.title=clock(h.checked_at)+" · "+h.detail+" · "+num(h.latency_ms)+" ms";strip.append(b);}row.append(head,strip);health.append(row);
  const lr=el("div","latency"),line=el("div","line"),track=el("div","track"),fill=el("span");line.append(el("span","",s.service),el("span","",s.p95_ms==null?"—":num(s.p95_ms)+" ms"));fill.style.width=((s.p95_ms||0)/maximum*100)+"%";if(s.p95_ms>s.warn_ms)fill.style.background="#cc8b2e";track.append(fill);lr.append(line,track);latency.append(lr);
 }
 renderObjectives(services);renderTable();
 $("incidentBadge").textContent=open+" open";$("incidentBadge").className="tag "+(open?"down":"operational");const timeline=$("timeline");timeline.replaceChildren();
 for(const i of incidents){const e=el("div","event"),sym=el("span","symbol",i.closed_at?"✓":"!"),body=el("div","eventMain");body.append(el("b","",i.service+" — "+(i.closed_at?"resolved":titles[i.severity])),el("p","",i.detail+" · Opened "+clock(i.opened_at)+(i.closed_at?" · Restored "+clock(i.closed_at)+" · Duration "+duration(i.opened_at,i.closed_at):" · Open for "+duration(i.opened_at,data.generated_at))));e.append(sym,body,el("time","",i.opened_at.slice(0,10)));timeline.append(e);}
 if(!incidents.length)timeline.append(el("div","empty","No confirmed incidents."));
 const sel=$("runbookService");sel.replaceChildren();for(const s of services){const op=el("option","",s.service);op.value=s.service;sel.append(op);}
 if(!selected||!services.some(s=>s.service===selected))selected=services.find(s=>s.state==="down"||s.state==="degraded")?.service||services[0]?.service;
 if(selected)sel.value=selected;renderRunbook();
}
function renderTable(){
 const tbody=$("services");tbody.replaceChildren();const filter=$("statusFilter").value;
 for(const s of data.services.filter(s=>filter==="all"||s.state===filter)){
  const r=el("tr"),n=el("td");n.append(el("b","",s.service),el("small","",s.category));const state=el("td");state.append(pill(s.state));
  r.append(n,state,...[s.check_type,s.uptime_pct==null?"—":s.uptime_pct.toFixed(1)+"%",s.latency_ms==null?"—":num(s.latency_ms)+" ms",clock(s.checked_at)].map(v=>el("td","",v)));tbody.append(r);
 }
 if(!tbody.children.length){const r=el("tr"),td=el("td","empty","No services match.");td.colSpan=6;r.append(td);tbody.append(r);}
}
function renderRunbook(){
 const s=data.services.find(s=>s.service===$("runbookService").value);if(!s)return;const box=$("runbookSteps");box.replaceChildren();
 const tips=s.check_type==="TCP"?["Verify hostname and port","Check DNS resolution and the TCP connection from the approved monitoring host. Review routes and firewall rules with the network owner."]:["Compare layers","Check the related TCP path, then inspect HTTP response codes and application logs. A successful TCP connection does not prove healthy HTTP."];
 for(const [title,description] of [["Confirm impact",s.service+" is "+titles[s.state].toLowerCase()+". Review recent samples, determine affected users and check whether other services are failing."],tips,["Escalate and mitigate","Share evidence with the service owner. Apply only an approved mitigation, such as restoring the simulated service; avoid unapproved production changes."],["Validate recovery","Wait for the confirmed recovery threshold, record impact and duration, review root cause and preventive follow-ups."]]){const d=el("div","runstep");d.append(el("b","",title),el("p","",description));box.append(d);}
}
async function update(){
 if(busy)return;busy=true;try{const w=Number($("window").value);if(isDemo)data={...demo,generated_at:now(),services:demo.services.map(s=>summarizeService(s,w))};else{const r=await fetch("/api/status?window="+w,{cache:"no-store"});if(!r.ok)throw Error("status");data=await r.json();}$("connection").textContent="";render();}catch{$("connection").textContent="Unable to retrieve status. Showing last available results.";}finally{busy=false;}
}
$("refresh").addEventListener("click",update);$("window").addEventListener("change",update);$("statusFilter").addEventListener("change",()=>{if(data)renderTable()});$("runbookService").addEventListener("change",()=>{selected=$("runbookService").value;renderRunbook()});
$("simulateDown").addEventListener("click",()=>drill("down"));$("simulateSlow").addEventListener("click",()=>drill("degraded"));$("simulateRecovery").addEventListener("click",()=>drill("operational"));
$("export").addEventListener("click",()=>{const a=el("a");if(!isDemo){a.href="/api/export";a.click();return;}const csv=["service,checked_at,healthy,latency_ms,observation,detail",...demo.services.flatMap(s=>s.history.map(h=>[s.service,h.checked_at,h.healthy,h.latency_ms,h.observation,h.detail].join(",")))].join("\n");const url=URL.createObjectURL(new Blob([csv],{type:"text/csv"}));a.href=url;a.download="infrawatch-demo-checks.csv";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)});
$("handover").addEventListener("click",()=>{
 if(!data)return;
 const lines=["# InfraWatch shift handover","Generated: "+data.generated_at,(isDemo?"Synthetic simulation":"Local monitored services"),"Window: "+$("window").value+" samples","", "## Service status"];
 for(const s of data.services)lines.push("- "+s.service+": "+titles[s.state]+"; availability "+(s.uptime_pct==null?"N/A":s.uptime_pct.toFixed(2)+"%")+"; P95 "+num(s.p95_ms)+" ms; last result "+s.detail);
 lines.push("","## Open incidents");
 const open=data.incidents.filter(i=>!i.closed_at);
 for(const i of open)lines.push("- "+i.service+": "+titles[i.severity]+" since "+i.opened_at+"; "+i.detail);
 if(!open.length)lines.push("No confirmed open incidents.");
 lines.push("","## Follow-up","Confirm scope and evidence, assign an owner, use approved mitigation, and validate recovery.");
 const a=el("a"),url=URL.createObjectURL(new Blob([lines.join("\n")],{type:"text/plain;charset=utf-8"}));a.href=url;a.download="infrawatch-handover.md";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
});
if(isDemo){$("demoBanner").hidden=false;$("modeLabel").textContent="Interactive simulation";}update();if(!isDemo)setInterval(update,5000);
