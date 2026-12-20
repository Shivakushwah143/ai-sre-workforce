import test from 'node:test';import assert from 'node:assert/strict';import {spanRows,timeline,activeMs,tokens} from './trace.js';
const t={elapsed_ms:10,spans:[{id:'r',parent_id:null,start_ns:0,end_ns:100},{id:'b',parent_id:'r',start_ns:20,end_ns:60},{id:'a',parent_id:'r',start_ns:10,end_ns:80}],metrics:[{name:'total_tokens',value:42}]};
test('nested spans and parallel visual widths',()=>{assert.deepEqual(spanRows(t).map(x=>x.depth),[0,1,1]);assert.deepEqual(timeline(t.spans[1],t),{left:20,width:40});assert.equal(activeMs([t]),10);assert.equal(tokens([t]),42);});
test('open parent not yet persisted is displayed',()=>{assert.equal(spanRows({spans:[{id:'x',parent_id:'missing'}]})[0].depth,0);});
