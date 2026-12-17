// ADR-0031/35. Run the bundled ELK implementation locally. Only synthetic IDs leave the graph model.
import ELK,{type ElkNode} from 'elkjs/lib/elk.bundled.js'
export const width=226,height=100
let engine:InstanceType<typeof ELK>|undefined
type Shape={vertices:{id:string}[];relations:{source:string;target:string}[]}
export async function layoutGraph({vertices,relations}:Shape){
  const keys=new Map(vertices.map((n,i)=>[n.id,'v'+i]))
  engine??=new ELK()
  const result:ElkNode=await engine.layout({
    id:'canvas',layoutOptions:{
      'elk.algorithm':'layered','elk.direction':'RIGHT','elk.edgeRouting':'ORTHOGONAL',
      'elk.spacing.nodeNode':'30','elk.layered.spacing.nodeNodeBetweenLayers':'88',
      'elk.layered.nodePlacement.strategy':'NETWORK_SIMPLEX','elk.spacing.componentComponent':'48',
      'elk.layered.mergeEdges':'true','elk.layered.considerModelOrder.strategy':'NODES_AND_EDGES'
    },
    children:vertices.map((v,i)=>({
      id:keys.get(v.id)!,width,height,layoutOptions:{'elk.portConstraints':'FIXED_SIDE'},
      ports:[{id:'i'+i,layoutOptions:{'elk.port.side':'WEST'}},{id:'o'+i,layoutOptions:{'elk.port.side':'EAST'}}]
    })),
    edges:relations.map((r,i)=>({id:'e'+i,sources:['o'+keys.get(r.source)!.slice(1)],targets:['i'+keys.get(r.target)!.slice(1)]}))
  })
  const positions=new Map<string,{x:number;y:number}>(),paths=new Map<number,string>()
  for(const n of result.children||[])positions.set(vertices[Number(n.id.slice(1))].id,{x:n.x!,y:n.y!})
  for(const edge of result.edges||[]){
    const section=edge.sections?.[0]
    if(section)paths.set(Number(edge.id.slice(1)),[section.startPoint,...(section.bendPoints||[]),section.endPoint]
      .map(({x,y},i)=>(i?'L':'M')+x+' '+y).join(' '))
  }
  return {positions,paths}
}
