// ADR-0031. No arbitrary paths, live credentials, proxying, writes or project data.
import { createServer } from 'node:http'
import { readFileSync } from 'node:fs'
const files=new Map([['/',['index.html','text/html']],['/workbench.js',['workbench.js','text/javascript']],
  ['/workbench.css',['workbench.css','text/css']]].map(([path,[name,type]])=>
  [path,[new URL('./dist/'+name,import.meta.url),type]]))
files.set('/demo',[new URL('./dist/工作台模板.html',import.meta.url),'text/html'])
const host='127.0.0.1'
const server=createServer((req,res)=>{
  const payload=files.get(req.url)
  if(req.headers.host!==host+':'+server.address().port||req.method!=='GET'||!payload) {
    res.writeHead(404).end()
    return
  }
  res.writeHead(200,{'Content-Type':payload[1]+'; charset=utf-8','Cache-Control':'no-store',
    'X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Referrer-Policy':'no-referrer'})
  res.end(readFileSync(payload[0]))
})
server.listen(0,host,()=>console.log('http://'+host+':'+server.address().port+'/'))
process.on('SIGINT',()=>server.close())
