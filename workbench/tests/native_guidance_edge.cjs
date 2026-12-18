// ADR-0049. Re-enter the real UI without consuming the creator's account.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
async function run(){
  const sample=JSON.parse((await input[Symbol.asyncIterator]().next()).value);
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page=await browser.newPage({viewport:{width:1560,height:970}});
  const at=s=>page.locator(s),errors=[],writes=[];
  const actions=at(".chat-actions");
  const button=name=>actions.getByRole("button",{name,exact:true});
  page.setDefaultTimeout(11000);
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{
    const route=new URL(r.url()).pathname.split("/").pop();
    if(["send","resume","run","retry","control","retry-evidence","extract-mechanics","check-gdd","gdd-focus","preflight","confirm","export"].includes(route))
      writes.push(route);
  });
  let phase="start";
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at('.ls-folder button[title=Harbor]').click();
    phase="first start";
    await at("#project-chat-mode-toggle").click();
    await at("#project-chat-mode-design").click();
    await button("核对视觉与交互").click();
    const card=at("#project-chat-checkpoint");
    const pick=name=>card.getByRole("button",{name}).click();
    const follow=card.getByText("Release outside the dial?",{exact:false});
    phase="native follow-up";
    await pick("Rotate dial");
    await follow.waitFor();
    assert.doesNotMatch(await card.innerText(), /信息层级|推不动箱子/);
    const before=writes.length;
    phase="restore";
    await page.reload();
    await follow.waitFor();
    assert.equal(writes.length,before);
    phase="advance";
    await pick("Cancel rotation");
    await card.getByText("What should stay visible?",{exact:false}).waitFor();
    await button("生成视觉与交互稿").waitFor();
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({followup:true,restored:true,advanced:true,writes}));
  } catch(e) {
    console.error(phase,errors,writes,(await at("#project-chat-checkpoint").innerText()).slice(-300));
    throw e;
  } finally {await browser.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
