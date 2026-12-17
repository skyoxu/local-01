// AD-8/10, ADR-0032. A version-local directed graph. IDs and group keys are opaque.
export type Item={id:string;group:string;dependencies:string[];implicitDependencies?:string[]}
export type Link={from:string;to:string;cycle:boolean;implicit:boolean}
export type Relation={id:string;source:string;target:string;pairs:Link[];cycle:boolean}
export type Vertex<T extends Item>={id:string;members:T[];internal:Link[];incoming:number;outgoing:number}
export type View={mode:'focus'|'overview'|'path';focus:string;end:string;up:number;down:number;grouped:boolean;group?:string}
export type Index<T extends Item>={items:Map<string,T>;links:Link[];up:Map<string,string[]>;down:Map<string,string[]>;roots:T[]}

function walk(start:string,edges:Map<string,string[]>,depth=Infinity,stop?:string){
  const found=new Set([start]),queue=[{id:start,d:0}]
  for(let i=0;i<queue.length;i++){
    const {id,d}=queue[i]
    if(d>=depth||id===stop)continue
    for(const n of edges.get(id)||[])if(!found.has(n)){
      found.add(n)
      queue.push({id:n,d:d+1})
    }
  }
  return found
}

// Iterative strongly connected components avoid recursion limits on long chains.
function components(up:Map<string,string[]>,down:Map<string,string[]>){
  const seen=new Set<string>(),order:string[]=[],parts=new Map<string,string>()
  for(const root of down.keys()){
    if(seen.has(root))continue
    const stack=[{id:root,exit:false}]
    while(stack.length){
      const {id,exit}=stack.pop()!
      if(exit){order.push(id);continue}
      if(seen.has(id))continue
      seen.add(id)
      stack.push({id,exit:true})
      for(const to of down.get(id)!)if(!seen.has(to))stack.push({id:to,exit:false})
    }
  }
  for(const root of order.reverse()){
    const stack=[root]
    while(stack.length){
      const id=stack.pop()!
      if(parts.has(id))continue
      parts.set(id,root)
      for(const n of up.get(id)!)if(!parts.has(n))stack.push(n)
    }
  }
  return parts
}
export function indexGraph<T extends Item>(input:T[]):Index<T>{
  const items=new Map(input.filter(x=>x.id).map(x=>[x.id,x]))
  const up=new Map<string,string[]>(),down=new Map<string,string[]>()
  for(const id of items.keys()){up.set(id,[]);down.set(id,[])}
  for(const row of items.values())for(const dep of new Set(row.dependencies)){
    if(!items.has(dep))continue
    up.get(row.id)!.push(dep)
    down.get(dep)!.push(row.id)
  }
  const parts=components(up,down)
  const links=[...down].flatMap(([from,list])=>list.map(to=>({
    from,to,cycle:parts.get(from)===parts.get(to),
    implicit:items.get(to)!.implicitDependencies?.includes(from)??false
  })))
  const roots=[...items.values()].filter(r=>!r.dependencies.length&&down.get(r.id)!.length)
  return {items,links,up,down,roots}
}

export function projectGraph<T extends Item>(index:Index<T>,view:View){
  const {items,links,down,up}=index
  const {focus,end,mode,grouped,group}=view
  let visible:Set<string>
  if(mode==='overview'){
    visible=new Set([...items.values()].filter(n=>group===undefined||n.group===group).map(n=>n.id))
  }else if(!items.has(focus))visible=new Set()
  else if(mode==='focus'){
    visible=new Set([...walk(focus,up,view.up),...walk(focus,down,view.down)])
  }else{
    // Intersect reachability sets rather than enumerating exponentially many routes.
    const forward=walk(focus,down,Infinity,end),back=walk(end,up,Infinity,focus)
    visible=new Set([...forward].filter(id=>back.has(id)&&focus!==end&&items.has(end)))
  }
  const vertices=new Map<string,Vertex<T>>(),relations=new Map<string,Relation>()
  const key=(n:T)=>grouped?'g:'+n.group:'n:'+n.id
  for(const item of items.values()){
    if(!visible.has(item.id))continue
    const id=key(item)
    if(!vertices.has(id))vertices.set(id,{id,members:[],incoming:0,outgoing:0,internal:[]})
    vertices.get(id)!.members.push(item)
  }
  for(const pair of links){
    if(!visible.has(pair.from)||!visible.has(pair.to))continue
    if(mode==='path'&&(pair.from===end||pair.to===focus))continue
    const source=key(items.get(pair.from)!),target=key(items.get(pair.to)!)
    if(grouped&&source===target){vertices.get(source)!.internal.push(pair);continue}
    const id=JSON.stringify([source,target])
    if(!relations.has(id)){
      relations.set(id,{id,source,target,pairs:[],cycle:false})
      vertices.get(source)!.outgoing++
      vertices.get(target)!.incoming++
    }
    const edge=relations.get(id)!
    edge.pairs.push(pair)
    edge.cycle||=pair.cycle
  }
  return {vertices:[...vertices.values()],relations:[...relations.values()],count:visible.size}
}
