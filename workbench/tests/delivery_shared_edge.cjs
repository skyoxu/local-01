// AD-7/12, ADR-0035. Only the isolated loopback test gateway.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const fs=require("node:fs"),crypto=require("node:crypto");
const input=JSON.parse(fs.readFileSync(0,"utf8"));
async function run(){
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const context=await browser.newContext({acceptDownloads:true,viewport:{width:1560,height:970},
    extraHTTPHeaders:{"Cf-Access-Jwt-Assertion":input.assertion}});
  const page=await context.newPage(),errors=[],calls=[],downloads={};
  page.setDefaultTimeout(11000);
  await page.route("**/*",route=>new URL(route.request().url()).origin===new URL(input.url).origin?
    route.continue():route.abort());
  page.on("pageerror",error=>errors.push(error.message));
  page.on("request",request=>calls.push(new URL(request.url()).pathname));
  const at=s=>page.locator(s),button=name=>page.getByRole("button",{name,exact:true});
  const owner=at("#delivery-owner");
  const count=action=>calls.filter(path=>path.endsWith("/delivery/"+action)).length;
  const open=async()=>{
    await page.goto(input.url);
    await at(".ls-observe").waitFor();
    assert.equal(await at("#connection").innerText(),"只读观察");
    await button(input.name).click();
    await owner.waitFor();
  };
  const save=async(control,key)=>{
    const pending=page.waitForEvent("download");
    await control.click();
    const file=await pending;
    assert.equal(await file.failure(),null);
    const zip=fs.readFileSync(await file.path());
    assert.equal(zip.subarray(0,2).toString(),"PK");
    downloads[key]=crypto.createHash("sha256").update(zip).digest("hex");
    await at('[data-snapshot="'+key+'"] [data-generated]').waitFor();
  };
  try{
    await open();
    for(const name of ["预审","上传","停止","发送","重试"])assert.ok(await button(name).isDisabled());
    assert.equal(await at(".ls-observe textarea").count(),0);
    await owner.getByRole("button",{name:"预审依据",exact:true}).click();
    assert.ok((await owner.innerText()).includes(input.review));
    const confirm=button("确认所见版本并签认 H1");
    assert.ok(await confirm.isDisabled());
    if(input.chosen){
      const evidence=at("[data-observed-review]");
      await evidence.locator("summary").first().click();
      const finding=evidence.locator('[data-finding="conflict"]');
      assert.match(await finding.innerText(),/Optional mode only/);
      assert.equal(await finding.locator("p small").count(),2);
      assert.equal(await evidence.locator("button:not(.ls-identifier > button[aria-expanded]),input,textarea,select").count(),0);
      await owner.getByText(/核对 .* 份原件及 SHA-256/).click();
      assert.equal(await at('[data-original="'+input.other+'"]').count(),0);
      const chosen=at('[data-original="'+input.chosen+'"]');
      await chosen.locator("summary").click();
      await chosen.locator("pre").waitFor();
      assert.equal(await chosen.locator("pre").innerText(),"New campaign: offline. approved");
      for(const route of ["confirm","export","preflight","select"])assert.equal(count(route),0);
      assert.deepEqual(errors,[]);
      console.log(JSON.stringify({browser:browser.version(),manual_revision:true,exclusion:true,confirm_posts:0}));
      return;
    }
    await owner.getByRole("checkbox").check();
    assert.equal(count("confirm"),0);
    assert.equal(count("export"),0);
    await page.route(new URL("/api/projects/delivery/confirm",input.url).href,async route=>{
      const response=await route.fetch({maxRedirects:0});
      assert.ok(response.ok());
      await route.abort();
    },{times:1});
    await confirm.click();
    await owner.getByText(/本组合已签认/).waitFor();
    assert.equal(count("receipt"),1);
    const snapshot=await at("[data-snapshot]").first().getAttribute("data-snapshot");
    assert.notEqual(snapshot,input.old);
    assert.equal(count("confirm"),1);
    assert.equal(count("export"),0);
    await open();
    assert.equal(count("confirm"),1);
    assert.equal(count("export"),0);
    await save(button("导出此快照并下载"),snapshot);
    await save(owner.getByRole("button",{name:/导出此历史快照/}),input.old);
    assert.equal(count("export"),2);
    assert.equal(count("export-receipt"),2);
    let lost,extraDownloads=0;
    page.on("download",()=>extraDownloads++);
    await page.route(new URL("/api/projects/delivery/export",input.url).href,async route=>{
      lost=route.request().postDataJSON().operation_id;
      const response=await route.fetch({maxRedirects:0});
      assert.ok(response.ok());
      await route.abort();
    },{times:1});
    await owner.getByRole("button",{name:/导出此历史快照/}).click();
    await at(".ls-observe").getByText(/交付包已生成，未确认下载/).waitFor();
    await owner.locator('[data-snapshot="'+input.old+'"] [data-generated="'+lost+'"]').waitFor();
    assert.equal(count("export"),3);
    assert.equal(extraDownloads,0);
    for(const route of ["preflight","select"])assert.equal(count(route),0);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({browser:browser.version(),snapshot,downloads,consent:true,
      confirmation_posts:count("confirm"),export_posts:count("export"),interrupted_export:lost,replayed_on_reopen:false}));
  }catch(error){
    console.error(error,errors,(await at(".ls-observe aside").innerText({timeout:600}).catch(()=>"Missing panel")).slice(0,450));
    process.exitCode=1;
  }finally{await browser.close()}
}
run().catch(error=>{console.error(error);process.exitCode=1});
