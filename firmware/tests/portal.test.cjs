const fs = require('fs');
const vm = require('vm');
const assert = require('assert/strict');
const root = require('node:path').resolve(__dirname, '..');
const nodes = new Map();
const element = id => {
  if (!nodes.has(id)) nodes.set(id, {textContent:'',className:'',listeners:{},addEventListener(n,f){this.listeners[n]=f;}});
  return nodes.get(id);
};
const buttons = ['fan','relay','rgb'].flatMap(target => ['true','false'].map(state => ({...element(target+state),dataset:{target,state}})));
let ready, timeout, socket;
class WS {static OPEN=1; constructor(){socket=this;this.readyState=1;this.sent=[];}send(data){this.sent.push(JSON.parse(data));}}
const context = vm.createContext({console, Math, Date, WebSocket:WS,
  window:{location:{host:'192.168.4.1',protocol:'http:'}},
  document:{getElementById:element,querySelectorAll:()=>buttons,addEventListener:(n,f)=>{ready=f;}},
  setTimeout:f=>{timeout=f;return 1;},clearTimeout:()=>{},setInterval:()=>1,clearInterval:()=>{},alert:()=>{}});
vm.runInContext(fs.readFileSync(root+'/data/script.js','utf8'),context);
ready();assert(buttons.every(b=>b.disabled));socket.onopen();
assert.equal(socket.sent[0].type,'get_status');
buttons[0].listeners.click();let request=socket.sent.at(-1);
assert.equal(request.type,'set_local_state');assert.equal(request.state,true);assert(buttons.every(b=>b.disabled));
const message=data=>socket.onmessage({data:JSON.stringify(data)});
message({type:'control_ack',request_id:'wrong',target:'fan',ok:true,state:true,confirmation:'firmware_state_only'});
assert.match(element('control-result').textContent,/Waiting/);
message({type:'control_ack',request_id:request.request_id,target:'fan',ok:true,state:false,confirmation:'firmware_state_only'});
assert.match(element('control-result').textContent,/failed/);
buttons[1].listeners.click();request=socket.sent.at(-1);assert.equal(request.state,false);
message({type:'control_ack',request_id:request.request_id,target:'fan',ok:true,state:false,confirmation:'firmware_state_only'});
assert.match(element('control-result').textContent,/physical actuation has not been verified/);
message({type:'local_status',temperature:28.25,humidity:60,light:40,fan:false,relay:true,rgb:false});
assert.equal(element('temperature').textContent,'28.3');assert.equal(element('state-relay').textContent,'On');
buttons[0].listeners.click();timeout();assert.match(element('control-result').textContent,/Timeout/);
socket.readyState=3;socket.onclose();assert(buttons.every(b=>b.disabled));assert.equal(element('temperature').textContent,'Unknown');
const source=fs.readFileSync(root+'/src/task_webserver.cpp','utf8');
assert(!/doc\["(?:wifi_pass|sys_token)"\]\s*=/.test(source),'credentials must not be echoed');
assert(source.includes('root["state"].is<bool>()'));
console.log('PASS: portal protocol/UI sensor render, controls bool/id/value/confirmation, mismatch, timeout, disconnect, no credential echo (Node VM, not browser/board)');
