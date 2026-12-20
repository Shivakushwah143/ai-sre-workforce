export function spanRows(trace){
 const spans=trace?.spans||[], children=new Map(), ids=new Set(spans.map(s=>s.id));
 for(const s of spans){const parent=ids.has(s.parent_id)?s.parent_id:null; if(!children.has(parent))children.set(parent,[]);children.get(parent).push(s);}
 const out=[],seen=new Set();function visit(p,depth){for(const s of children.get(p)||[]){if(seen.has(s.id))continue;seen.add(s.id);out.push({...s,depth});visit(s.id,depth+1);}}
 visit(null,0);return out;
}
export function timeline(s,trace){const total=Math.max(1,...(trace.spans||[]).map(x=>x.end_ns));return {left:100*s.start_ns/total,width:Math.max(.4,100*(s.end_ns-s.start_ns)/total)};}
export function activeMs(traces){return (traces||[]).reduce((n,t)=>n+(t.elapsed_ms||0),0);}
export function tokens(traces){return (traces||[]).flatMap(t=>t.metrics||[]).filter(m=>m.name==='total_tokens').reduce((n,m)=>n+m.value,0);}
