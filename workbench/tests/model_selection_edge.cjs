// ADR-0039. Exercise both composers against a paired, isolated production UI.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
const stream=input[Symbol.asyncIterator]();
async function run(){
  const sample=JSON.parse((await stream.next()).value);
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page=await browser.newPage({viewport:{width:1540,height:960}});
  page.setDefaultTimeout(9000);
  const at=s=>page.locator(s), errors=[], sent=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{
    if(r.url().endsWith("/chat/send"))sent.push(r.postDataJSON()._model);
  });
  const main="#project-chat",child=main+"-child";
  const picker=id=>at(id+"-send-model");
  const folder=name=>at('.ls-folder button[title="'+name+'"]');
  const menu=at("#ls-model-options");
  const names=["GPT-6.2 Sol","GPT-6.1 Sol"];
  if(sample.stage==="api")names.push("GPT-5.4");
  const picked=names.at(-1);
  async function check(id){
    const p=await picker(id).boundingBox(),s=await at(id+"-send").boundingBox();
    assert.ok(p&&s&&p.x+p.width<=s.x+1&&Math.abs(p.y+p.height/2-s.y-s.height/2)<3,JSON.stringify({p,s}));
  }
  async function send(id,text){
    await at(id+"-text").fill(text);
    await at(id+"-send").click();
  }
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await folder("Harbor").click();
    await at(main+"-timeline").getByText("Later text").first().waitFor();
    await check(main);
    await picker(main).click();
    assert.deepEqual(await menu.getByRole("menuitemradio").allTextContents(),names);
    assert.equal(await menu.locator("select,input").count(),0);
    await menu.getByRole("menuitemradio",{name:picked}).click();
    await folder("Clock").click();
    await picker(main).filter({hasText:names[0]}).waitFor();
    await at(".ls-recent button").filter({hasText:"Anchor"}).first().click();
    await picker(main).filter({hasText:picked}).waitFor();
    await page.waitForFunction(()=>!Object.keys(sessionStorage).some(k=>k.startsWith("local01.unsaved.")));
    await page.reload({waitUntil:"commit"});
    await picker(main).filter({hasText:picked}).waitFor();
    await page.getByRole("button",{name:"子智能体",exact:true}).click();
    await page.getByRole("tab",{name:/Public scope/}).first().click();
    await picker(child).filter({hasText:picked}).waitFor();
    await check(child);
    assert.deepEqual(sent,[]);
    await send(main,"First sample");
    await at(main+"-timeline").getByText("Working",{exact:false}).last().waitFor();
    await send(main,"Queued sample");
    await at(main+"-queue").getByText(/Queued sample/).waitFor();
    await picker(child).click();
    await menu.getByRole("menuitemradio",{name:names[0]}).click();
    assert.equal(await picker(main).innerText(),names[0]);
    process.stdout.write("queued\n");
    await stream.next();
    await at(main+"-timeline").getByText("Received 2",{exact:false}).last().waitFor();
    await at(main+"-discussion").click();
    await send(child,"Child sample");
    await at(child+"-timeline").getByText("Received 3",{exact:false}).last().waitFor();
    assert.equal(sent.length,3);
    assert.ok(sent.every(s=>Object.keys(s).sort().join(",")==="id,revision"));
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({edge:browser.version(),choices:names.length,restored:true,queued:true,child:true}));
  }catch(e){
    console.error(errors,sent.map(s=>s?.id),(await at("body").innerText()).slice(-460));
    throw e;
  }finally{input.close();await browser.close()}
}
run().catch(e=>{console.error(e);input.close();process.exitCode=1})
