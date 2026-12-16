const {test}=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const source=fs.readFileSync("vibe/cli/robo/astra.js","utf8");
const context={window:{}};vm.createContext(context);vm.runInContext(source+";globalThis.parse=parseAstraPlan;globalThis.validate=validateAstraScene;globalThis.inPolygon=pointInPolygon;globalThis.confirmStop=confirmAstraStop;globalThis.takeAfterStop=takeAstraAfterStop;globalThis.deferAstra=q=>{astraAfterStop=q}",context);
const valid=(action,target=null,x=null,y=null,reply="Inspect scene.")=>JSON.stringify({action,target,x,y,reply});
test("accepts each fixed Robo action",()=>{
 for(const text of [valid("hover","green"),valid("stack"),valid("place",null,.2,.8),valid("answer",null,null,null,"The arm is ready."),valid("clarify")])
  assert.equal(context.parse(text).plan.action,JSON.parse(text).action);
});
test("checks model actions against measured targets and the table",()=>{
 const frame={targets:{red:[.2,.1,.8],green:[-.2,.1,.8]},overlay:{red:[.25,.45],green:[.7,.45],hand:[.5,.2],table:[[.1,.2],[.1,.9],[.9,.9],[.9,.2]]}};
 assert.equal(context.validate(JSON.parse(valid("stack")),frame),null);
 assert.match(context.validate(JSON.parse(valid("hover","blue")),frame),/clearly visible/);
 assert.match(context.validate(JSON.parse(valid("place",null,.05,.5)),frame),/outside/);
 assert.match(context.validate(JSON.parse(valid("place",null,.27,.45)),frame),/close to a block/);
 assert.match(context.validate(JSON.parse(valid("place",null,.5,.22)),frame),/close to the robot arm/);
 assert.equal(context.validate(JSON.parse(valid("place",null,.5,.7)),frame),null);
});
test("waits for the acknowledged stop and its fresh idle frame",()=>{
 const query={id:"astra-stop",task:"task-a",text:"inspect"};
 context.deferAstra(query);
 assert.equal(context.takeAfterStop({status:"stopped"},"task-a"),null);
 context.confirmStop();
 assert.equal(context.takeAfterStop({status:"running"},"task-a"),null);
 assert.equal(context.takeAfterStop({status:"stopped",frame:12},"task-b"),null);
 context.deferAstra(query);
 context.confirmStop();
 assert.equal(context.takeAfterStop({status:"stopped",frame:12},"task-a").id,"astra-stop");
});
test("rejects malformed, hidden commands, and unsafe values",()=>{
 for(const text of ["not json",JSON.stringify({action:"run",target:null,x:null,y:null,reply:"Go"}),valid("hover","blue"),valid("hover","green",.5,.5),valid("stack", "green"),valid("place",null,1,.5),valid("place",null,NaN,.5),valid("answer",null,null,null,"a".repeat(241)),JSON.stringify({action:"answer",target:null,x:null,y:null,reply:"ready",shell:"rm"})])
  assert.ok(context.parse(text).error,text);
});
