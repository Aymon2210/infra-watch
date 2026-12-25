const test=require("node:test"),assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs"),path=require("node:path");
const root=path.resolve(__dirname,"..");
class Element{
 constructor(){this.children=[];this.events={};this.style={};this.textContent="";this.value="";}
 append(...items){this.children.push(...items)}
 replaceChildren(...items){this.children=[...items]}
 addEventListener(k,f){this.events[k]=f}
 fire(k){this.events[k]()}
}
test("simulation: outage and recovery, objective breach, state filter",()=>{
 const html=fs.readFileSync(path.join(root,"simulation.html"),"utf8");
 const elements=Object.fromEntries([...html.matchAll(/id="([^"]+)"/g)].map(m=>[m[1],new Element()]));
 elements.window.value="30";elements.statusFilter.value="all";
 const doc={documentElement:{dataset:{demo:"true"}},getElementById:id=>elements[id],createElement:()=>new Element()};
 vm.runInNewContext(fs.readFileSync(path.join(root,"dashboard.js"),"utf8"),{document:doc,location:{protocol:"https:"}});
 assert.equal(elements.connection.textContent,"");
 assert.equal(elements.metrics.children.length,4);
 assert.equal(elements.objectiveRows.children.length,3);
 assert.equal(elements.topologyRows.children.length,3);
 assert.equal(elements.resourceRows.children.length,3);
 assert.equal(elements.incidentBadge.textContent,"0 open");
 elements.simulateDown.fire("click");
 assert.equal(elements.incidentBadge.textContent,"1 open");
 assert.equal(elements.objectiveRows.children[0].children[3].textContent,"Below objective");
 elements.statusFilter.value="down";elements.statusFilter.fire("change");
 assert.equal(elements.services.children.length,1);
 assert.match(elements.diagnosis.children[0].textContent,/Application-layer failure/);
 elements.alertRows.children[0].children[1].fire("click");
 assert.equal(elements.alertRows.children[0].children[1].textContent,"Acknowledged");
 elements.guidedRecovery.fire("click");
 assert.equal(elements.incidentBadge.textContent,"0 open");
 assert.match(elements.timeline.children[0].children[1].children[0].textContent,/resolved/);
 elements.drillTarget.value="Directory network path";
 elements.simulateDown.fire("click");
 assert.match(elements.diagnosis.children[0].textContent,/Network connectivity failure/);
 assert.match(elements.diagnosis.children[2].textContent,/TCP connection refused/);
});
