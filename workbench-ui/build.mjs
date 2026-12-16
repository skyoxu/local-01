// ADR-0031. Release only local, version-locked assets, never a dev server or CDN.
import { build, transform } from 'esbuild'
import { mkdirSync,writeFileSync,readFileSync } from 'node:fs'
mkdirSync('dist',{recursive:true})
await build({entryPoints:['src/main.tsx'],bundle:true,format:'iife',platform:'browser',target:'es2022',
  outfile:'dist/workbench.js',minify:true,legalComments:'eof',define:{'process.env.NODE_ENV':'"production"'}})
const source=`<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'none'; base-uri 'none'; form-action 'none'">
<title>Local · 工作台模板预览</title>
<link rel="stylesheet" href="./workbench.css"><script defer src="./workbench.js"></script>
</head><body><div id="root"></div></body></html>
`
writeFileSync('dist/index.html',source)
import {createHash} from 'node:crypto'
const script=readFileSync('dist/workbench.js','utf8').replaceAll('</script','<\\/script')
const style=readFileSync('dist/workbench.css','utf8')
const hash=text=>'sha256-'+createHash('sha256').update(text).digest('base64')
const portable=source.replace("script-src 'self'", "script-src '"+hash(script)+"'")
  .replace("style-src 'self'", "style-src '"+hash(style)+"'")
  .replace(/<link .+<\/script>/,()=>'<style>'+style+'</style>')
  .replace('</body>',()=>'<script>'+script+'</script></body>')
writeFileSync('dist/工作台模板.html',portable)

// ADR-0031. Keep the authenticated entry independent of demo seeds and transport.
const live=await build({entryPoints:['src/live/Studio.tsx'],bundle:true,format:'iife',platform:'browser',target:'es2022',
  outfile:'dist/studio.js',supported:{'template-literal':false},minify:true,legalComments:'eof',metafile:true,write:false,
  define:{'process.env.NODE_ENV':'"production"'}})
if(Object.keys(live.metafile.inputs).some(f=>/src\/(examples|main|Shell|Chat|Parts)\./.test(f)))
  throw new Error('Demo code referenced in the desktop entry')
for(const file of live.outputFiles)writeFileSync(file.path,file.contents)

// ADR-0031 / ADR-0035. One desktop asset pair works with the running pinned gateway.
// The original controller is readable, including its request and receipt handling.
const main=live.outputFiles.find(file=>file.path.endsWith('studio.js')).text
const css=live.outputFiles.find(file=>file.path.endsWith('studio.css')).text
// View selection only. The gateway still authorizes every request and workspace.js
// only unhides the workbench after the identity request succeeds.
const local="location.protocol === 'http:' && location.hostname === '127.0.0.1'"
const invited=`['https://local01.example.invalid','https://gdd.example.invalid'].includes(location.origin) && document.querySelector('script[src="/local01-access.js"]')`
const studioPage=`typeof document !== 'undefined' && document.getElementById('project-chat-form') && ((${local}) || (${invited}))`
const banner='/* Generated from workbench-ui/src/live by npm run build. */\n'
const sources=['workspace-request.js','workspace.css']
const clean=path=>readFileSync('src/live/'+path,'utf8').replaceAll('\r\n','\n').trimEnd()+'\n'
// Keep the read-only invitation check in the same authorized asset as its caller.
const challenge=await transform(clean('invited-recheck.js'),{minify:true,target:'es2022'})
const bundles=[clean(sources[0])+clean('model-picker.js')+clean('agent-tabs.js')+clean('checkpoint-assist.js')+clean('checkpoint-card.js')+challenge.code+banner+'if ('+studioPage+') {\n'+main+'\n}\n',clean(sources[1])+banner+css.trimEnd()+'\n\n'+clean('chat-overrides.css')]
for(const [i,file] of sources.entries()){
  const path='../workbench/web/'+file
  const before=readFileSync(path,'utf8').replaceAll('\r\n','\n')
  if(before.trim()!==clean(file).trim()&&!before.includes(banner))
    throw new Error('Unrecognized web source. Preserve local changes in src/live before building: '+file)
  if(before!==bundles[i])writeFileSync(path,bundles[i])
}
