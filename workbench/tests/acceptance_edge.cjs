// ADR-0035. Route only the fixed synthetic origin to the unpublished invitation fixture.
const {readFileSync} = require('node:fs')
const {request} = require('node:http')
const assert = require('node:assert/strict')
const {chromium} = require('../../logs/local01/tooling/browser-test/node_modules/playwright-core')
const input = JSON.parse(readFileSync(0,'utf8'))

async function exercise() {
  const browser = await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true})
  const errors = []
  try {
    async function enter(assertion) {
      const page = await browser.newPage({serviceWorkers:'block'})
      page.setDefaultTimeout(6000)
      page.on('pageerror',e=>errors.push(e.message))
      await page.route('**/*', async route=>{
        const req=route.request(), url=new URL(req.url())
        if (url.origin!==input.origin) return route.abort()
        const original=await req.allHeaders()
        const headers={host:'127.0.0.1:18765','X-Local01-Public-Host':url.host,
          'Cf-Access-Jwt-Assertion':assertion}
        for(const key of ['origin','authorization','content-type','sec-fetch-site'])if(original[key])headers[key]=original[key]
        const response=await new Promise((resolve,reject)=>{
          const call=request({host:'127.0.0.1',port:input.port,path:url.pathname,method:req.method(),headers},res=>{
            const data=[]
            res.on('data',chunk=>data.push(chunk))
            res.on('end',()=>resolve({status:res.statusCode,body:Buffer.concat(data),
              headers:{'content-type':res.headers['content-type']||'text/plain',
                'content-security-policy':res.headers['content-security-policy']||"default-src 'none'"}}))
          })
          call.on('error', reject)
          call.end(req.postDataBuffer())
        })
        await route.fulfill(response)
      })
      await page.goto(input.origin)
      await page.locator('#sample').filter({hasText:'paper boat'}).waitFor()
      return page
    }
    const first=await enter(input.first)
    assert.match(await first.locator('#connection').innerText(),/主操作人/)
    await first.locator('#new-project').click()
    await first.locator('#project-name').fill('Synthetic Bridge')
    await first.locator('#create-project').click()
    await first.locator('#active-title').filter({hasText:'Synthetic Bridge'}).waitFor()
    const second=await enter(input.second)
    assert.match(await second.locator('#connection').innerText(),/只读观察/)
    for(const id of ['new-project','create-project'])assert.ok(await second.locator('#'+id).isDisabled())
    await second.locator('#rescan').click()
    await second.locator('[data-project="Synthetic Bridge"]').click()
    await second.locator('#sample').filter({hasText:'临时项目'}).waitFor()
    await second.locator('[data-project="Synthetic Harbor"]').click()
    await second.locator('#sample').filter({hasText:'paper boat'}).waitFor()
    assert.deepEqual(errors,[])
    console.log(JSON.stringify({edge:browser.version(),created:true,observerRead:true,createDisabled:true}))
  } finally { await browser.close() }
}
exercise().catch(e=>{console.error(e.message);process.exitCode=1})
