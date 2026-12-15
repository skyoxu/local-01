// AD-6/8, ADR-0031/35. Exercise the main suggestion bar and actual file picker.
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
async function run(){
  const sample=JSON.parse(readFileSync(0,"utf8"));
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page=await browser.newPage({viewport:{width:1540,height:970}});
  const at=s=>page.locator(s);
  const button=name=>page.getByRole("button",{name,exact:true});
  const errors=[],calls=[];
  let stage="pair";
  page.setDefaultTimeout(12000);
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{
    if(/\/(send|resume|run|retry|control|revise|check-gdd)$/.test(new URL(r.url()).pathname))calls.push(new URL(r.url()).pathname);
  });
  async function select(name){
    const folder=at(".ls-folder button[title="+name+"]");
    if(await folder.getAttribute("aria-expanded")==="true")await folder.click();
    await folder.click();
    await page.waitForFunction(id=>studioNavigation().active===id&&!document.getElementById("project-chat-threads").disabled,sample.projects[name].project_id);
  }
  async function upload(name){
    await at("#project-chat-mode-toggle").click();
    const dialog=page.waitForEvent("filechooser");
    await button("上传原始GDD").click();
    await (await dialog).setFiles({name,mimeType:"text/plain",buffer:Buffer.from("Harbor\n  Turn a dial\n  @test private child")});
  }
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at("#live-studio .ls-nav").waitFor();
    await select("Harbor");
    stage="invalid format";
    await upload("other.md");
    await at("#project-chat-attachment-note").filter({hasText:".txt"}).waitFor();
    const organize=button("原始GDD整理分析"),create=button("用这份分析创建简报");
    assert.equal(await organize.count(),0);
    stage="original suggestion";
    await upload("harbor.TXT");
    await organize.waitFor();
    await at("#project-chat-attachment-clear").click();
    await organize.waitFor({state:"hidden"});
    await upload("harbor.TXT");
    await at("#project-chat-text").fill(sample.notes);
    await organize.waitFor();
    assert.deepEqual(calls,[]);
    stage="analyze";
    await organize.click();
    await at("#project-chat-timeline").getByText(sample.reply,{exact:true}).first().waitFor();
    await create.waitFor();
    assert.equal(calls.length,1);
    stage="recover";
    await page.reload();
    await create.waitFor();
    await select("Other");
    assert.equal(await create.isVisible(),false);
    await select("Harbor");
    await create.waitFor();
    assert.equal(calls.length,1);
    stage="brief";
    await create.click();
    const adopt=button("采纳简报");
    await adopt.waitFor();
    const timeline=at("#project-chat-timeline");
    assert.match(await timeline.textContent(),/核心玩法方向/);
    assert.match(await timeline.textContent(),/哪些机制必须保留/);
    stage="adopt";
    await adopt.click();
    await button("开始编写 GDD").waitFor();
    assert.equal(calls.length,3);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({edge:browser.version(),calls,formatRejected:true,reopen:true,questions:true}));
  }catch(error){
    const last=async id=>at("#project-chat-"+id).textContent({timeout:300}).catch(()=>"");
    throw Error(JSON.stringify({stage,errors,calls,note:await last("note"),guide:await last("guide-note"),
      actions:await last("actions"),tail:(await last("timeline")).slice(-250)})+error.stack);
  }finally{await browser.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1});
