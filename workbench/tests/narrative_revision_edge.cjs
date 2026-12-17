// AD-6/9, ADR-0035. Local pairing, visible Studio controls, synthetic project.
const assert = require("node:assert/strict");
const {chromium} = require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const sample = JSON.parse(require("node:fs").readFileSync(0,"utf8"));

async function run(){
  const browser = await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page = await browser.newPage({viewport:{width:1540,height:980}});
  page.setDefaultTimeout(20000);
  const at = query=>page.locator(query), chat = id=>at("#project-chat-"+id);
  const transcript = chat("timeline"), button = name=>transcript.getByRole("button",{name}).first();
  const actions = chat("actions");
  const invitation = actions.getByRole("button",{name:/^进入访谈/});
  const errors = [], writes = [];
  page.on("pageerror", error=>errors.push(error.message));
  page.on("request", request=>{
    if(/\/(send|resume|run|select|confirm|export)$/.test(request.url())) writes.push(new URL(request.url()).pathname);
  });
  const saved = ()=>page.waitForFunction(()=>!Object.keys(sessionStorage).some(k=>k.startsWith("local01.unsaved.")));
  let stage="opening";
  async function send(value){
    stage = value;
    await chat("text").fill(value);
    await saved();
    await chat("send").click();
  }
  async function plot(n){
    for(let i=1;i<=11;i++){
      stage = "Plot "+n+"."+i+"?";
      await transcript.getByText(stage,{exact:false}).first().waitFor();
      await actions.getByRole("button",{name:i===11?"完成并保存":"继续",exact:true}).click();
    }
    await invitation.waitFor();
  }
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at("#live-studio .ls-nav").waitFor();
    const folder=at(".ls-folder button[title=Harbor]");
    if(await folder.getAttribute("aria-expanded")==="true") await folder.click();
    await folder.click();
    await page.waitForFunction(id=>studioNavigation().active===id &&
      !document.getElementById("project-chat-threads").disabled,sample.project);
    await chat("mode-toggle").click();
    await chat("mode-design").click();
    await saved();
    await send("Create brief A");
    await actions.getByRole("button",{name:"采纳简报"}).waitFor();
    await actions.getByRole("button",{name:"采纳简报",exact:true}).click();
    await page.waitForFunction(()=>document.getElementById("guide-brief").value.length===64);
    await send("Create GDD A");
    await page.waitForFunction(()=>document.getElementById("guide-draft").value.length===64 &&
      document.getElementById("rule-checks").evidence?.save_evidence?.jobs?.every(job=>job.state==="completed"));
    const draft = await at("#guide-draft").inputValue();
    await send("Create narrative");
    await plot(1);
    stage="interview";
    await invitation.click();
    await transcript.getByText(/影响 · /).first().waitFor();
    await chat("checkpoint").getByText(/访谈第 1 \/ 3 轮/).waitFor();
    await chat("checkpoint").getByRole("button",{name:"Keep the gates locked.",exact:true}).click();
    await actions.getByRole("button",{name:"采纳",exact:true}).click();
    stage="adopted";
    const prepare = button("准备重新生成叙事");
    await prepare.waitFor();
    await chat("text").fill("Preserve this draft");
    await saved();
    await prepare.click();
    assert.equal(await chat("text").inputValue(),"Preserve this draft");
    await chat("text").fill("");
    await saved();
    const count=writes.length;
    await prepare.click();
    await at('button[title^="移除草稿引用 "]').first().waitFor();
    await saved();
    assert.match(await chat("text").inputValue(),/重新生成叙事/);
    assert.equal(await at("#guide-draft").inputValue(),draft);
    assert.equal(writes.length,count);
    await chat("send").click();
    assert.equal(await at(".ls-version-prompt").count(),0);
    await plot(2);
    assert.deepEqual(errors,[]);
    assert.ok(!writes.some(path=>/\/(select|confirm|export)$/.test(path)));
    console.log(JSON.stringify({browser:browser.version(),draft,preserved:true,automatic_dispatches:0}));
  }catch(error){
    const notes=await Promise.all(["note","guide-note","child-note","child-timeline","timeline"].map(
      id=>chat(id).textContent({timeout:500}).catch(()=>"")));
    throw new Error([stage,error,...errors,...notes.map(n=>n.slice(-310))].join("\n"));
  }finally{await browser.close()}
}
run().catch(error=>{console.error(error.message);process.exitCode=1});
