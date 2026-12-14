// AD-6/8/9 and ADR-0031/35. Temporary Edge profile, only local paired test service and synthetic inputs.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const {createHash}=require("node:crypto");
const {readFileSync}=require("node:fs");
const {join}=require("node:path");
const input=require("node:readline").createInterface({input:process.stdin});
const stream=input[Symbol.asyncIterator]();
async function next(stage){
  if(stage)console.log(stage);
  return JSON.parse((await stream.next()).value);
}

async function run(){
  const sample=await next();
  const context=await chromium.launchPersistentContext(sample.profile,{channel:"msedge",chromiumSandbox:true,
    headless:true,acceptDownloads:true,downloadsPath:sample.downloads,viewport:{width:1540,height:980}});
  const page=await context.newPage(), errors=[], files=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.setDefaultTimeout(11000);
  const at=s=>page.locator(s);
  const button=name=>page.getByRole("button",{name,exact:true});
  const main="#project-chat", child=main+"-child";
  const ready=()=>at(main+"-threads:enabled").waitFor({state:"attached"});
  const settled=()=>page.waitForFunction(()=>!Object.keys(sessionStorage).some(k=>k.startsWith("local01.unsaved.")));
  const folder=name=>at('.ls-folder button[title="'+name+'"]');
  const sampleId=key=>sample.samples[key].version_id;
  const anchor=at('.ls-inside[aria-label="Harbor 的会话"] .ls-item[aria-current=true] button[title="Anchor"]');
  async function atAnchor(){
    await page.waitForFunction(({harbor,anchor})=>{
      const nav=globalThis.studioNavigation?.();
      return nav?.active===harbor && nav.thread===anchor;
    },{harbor:sample.harbor,anchor:sample.anchor});
    await anchor.waitFor();
    await ready();
  }
  let phase="pair";
  async function pick(prefix,text,key){
    phase="pick "+prefix+" "+key;
    const field=at(prefix+"-text"), id=sampleId(key);
    await field.fill(text+"@"+id.slice(0,12));
    const option=at(prefix+'-mentions [data-version="'+id+'"]');
    await option.waitFor();
    const label=await option.innerText();
    assert.ok(label.includes(sample.samples[key].filename)&&label.includes(id.slice(0,12)));
    assert.match(label,/简报|研究/);
    assert.match(label,/任务|会话/);
    await field.press("ArrowDown");
    await field.press("Enter");
    await at(prefix+"-pins button").filter({hasText:id.slice(0,12)}).waitFor();
    assert.equal(await field.inputValue(),text);
    await settled();
  }
  async function send(prefix,path,status){
    const response=page.waitForResponse(r=>r.url().endsWith(path));
    await at(prefix+"-send").click();
    const result=await response;
    assert.equal(result.status(),status,JSON.stringify((await result.json()).error));
    return result.json();
  }
  try {
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await folder("Harbor").click();
    await atAnchor();
    await at(".ls-artifacts").waitFor();
    for(const [key,item] of Object.entries(sample.samples)){
      phase="download "+key;
      const row=at('.ls-artifact[data-version="'+item.version_id+'"]');
      assert.equal(await row.getAttribute("data-sha256"),item.sha256);
      await row.click();
      const article=at('.ls-artifacts article[data-version="'+item.version_id+'"]');
      await article.waitFor();
      assert.doesNotMatch(await article.innerText(),/已签认/);
      if(key.startsWith("Report"))assert.match(await article.innerText(),/https:\/\/example.com\/tides/);
      const saving=page.waitForEvent("download");
      await button("下载此版本").click();
      const file=await saving;
      assert.equal(file.suggestedFilename(),item.filename);
      const path=join(sample.downloads,key+".md");
      await file.saveAs(path);
      const bytes=readFileSync(path);
      const digest=createHash("sha256").update(bytes).digest("hex");
      assert.ok(bytes.length&&bytes.toString().includes(key));
      assert.equal(digest,item.sha256);
      files.push({...item,downloaded_sha256:digest,bytes:bytes.length});
      await button("全部版本").click();
    }
    phase="research";
    await at(main+"-mode-toggle").click();
    await at(main+"-mode-research").click();
    const field=at(main+"-text");
    await field.fill("Tide @");
    const only=at(main+"-mentions [role=option]");
    await only.first().waitFor();
    assert.equal(await only.count(),1);
    assert.match(await only.innerText(),/公开来源.*https:\/\/example.com\/tides/);
    await field.press("Escape");
    assert.equal(await field.inputValue(),"Tide ");
    await field.fill("");
    await at(main+"-mode-exit").click();
    await at(main+"-mode-toggle").click();
    await at(main+"-mode-design").click();
    await pick(main,"Create brief","Brief-B");
    await at(main+"-pins button").click();
    await pick(main,"Create brief","Brief-A");
    phase="open Clock during the project-list refresh";
    // selectProject renders the new project before awaiting its list scan. Hold that exact window open.
    let release;
    const gate=new Promise(resolve=>{release=resolve;});
    const projects="**/api/projects";
    await page.route(projects,async route=>{
      if(route.request().method()==="GET")await gate;
      await route.continue();
    });
    try{
      const refresh=page.waitForRequest(r=>r.method()==="GET" && r.url().endsWith("/api/projects"));
      await folder("Clock").click();
      await refresh;
      await page.waitForFunction(other=>studioNavigation().active===other,sample.other);
      await at('.ls-folder[aria-current=true] button[title="Clock"]').waitFor();
      assert.equal(await anchor.count(),0);
      await at('.ls-inside[aria-label="Harbor 的会话"] button[title="Anchor"]').click();
    }finally{
      release();
      await page.unrouteAll({behavior:"wait"});
    }
    phase="return to Harbor / Anchor after one click";
    await atAnchor();
    await at(main+"-pins button").filter({hasText:sampleId("Brief-A").slice(0,12)}).waitFor();
    assert.equal(await field.inputValue(),"Create brief");
    await settled();
    phase="recover Harbor / Anchor after reload";
    await page.reload();
    await atAnchor();
    await at(main+"-pins button").filter({hasText:sampleId("Brief-A").slice(0,12)}).waitFor();
    assert.equal(await field.inputValue(),"Create brief");
    await next("reopened");
    phase="delegate";
    await send(main,"/chat/send",200);
    await at(child+"-timeline").getByText(/Who will play/).first().waitFor();
    await pick(child,"Puzzle fans","Report-B");
    await next("damage");
    phase="refuse";
    const denial=await send(child,"/execution/resume",400);
    assert.equal(denial.error.code,"artifact_changed");
    assert.equal(await at(child+"-text").inputValue(),"Puzzle fans");
    await at(child+"-pins button").waitFor();
    await next("refused");
    await at(child+"-pins button").click();
    await pick(child,"Puzzle fans","Brief-B");
    await send(child,"/execution/resume",200);
    await at(child+"-timeline").getByText(/采纳简报/).first().waitFor();
    await at(child+"-pins button").waitFor({state:"hidden"});
    await at(main+"-mode-exit").click();
    await pick(main,"Discuss the report","Report-A");
    await send(main,"/chat/send",200);
    await at(main+"-timeline").getByText("Stored answer").last().waitFor();
    await at(main+"-pins button").waitFor({state:"hidden"});
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({browser:context.browser().version(),files,scope:"verified public URL only",
      keyboard:["search","ArrowDown","Enter","Escape","remove","reselect"],error:denial.error.code}));
  }catch(error){
    console.error(phase,error,errors,(await at("body").innerText()).slice(-970));
    process.exitCode=1;
  }finally{
    await context.close();
    input.close();
  }
}
run().catch(e=>{console.error(e);input.close();process.exitCode=1});
