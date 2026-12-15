// AD-8 and ADR-0035. Paired Studio with a controlled streaming provider.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const sample=JSON.parse(require("node:fs").readFileSync(0,"utf8"));
const assert=require("node:assert/strict");
(async()=>{
 const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
 const page=await browser.newPage({viewport:{width:1440,height:930}});
 const at=s=>page.locator(s), chat=s=>at("#project-chat"+s), input=chat("-text"), send=chat("-send");
 page.setDefaultTimeout(12000);
 const sends=[], errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 page.on("request",r=>{if(r.url().endsWith("/chat/send"))sends.push(r.postDataJSON().text)});
 try{
 await page.goto(sample.bootstrap,{waitUntil:"commit"});
 await at("#live-studio .ls-nav").waitFor();
 const folder=at(".ls-folder button[title=Harbor]");
 if(await folder.getAttribute("aria-expanded")==="true")await folder.click();
 await folder.click();
 await page.waitForFunction(id=>studioNavigation().active===id&&!document.getElementById("project-chat-threads").disabled,sample.project);
 const start=()=>page.evaluate(()=>{
   window.samples=[];
   const sample=()=>{
    const row=[".ls-main","#project-chat",".project-chat-composer","#project-chat-send","#project-chat-timeline"].map(s=>{
     const {x,y,width,height}=document.querySelector(s).getBoundingClientRect();return [x,y,width,height].map(Math.round).join(",");
    }).join(" ");
    if(window.samples.at(-1)!==row)window.samples.push(row);
    window.frame=requestAnimationFrame(sample);
   };sample();
 });
 const end=()=>page.evaluate(()=>{cancelAnimationFrame(window.frame);return window.samples});
 const type=async t=>{await input.fill(t);await input.press("Enter")};
 const wait=async t=>{await chat("-timeline").getByText("Received "+t,{exact:true}).waitFor()};

 const stop = at('#project-chat-send[data-action=stop]:enabled');
 const queue = chat("-queue-list"), pause = chat("-queue-pause");
 const count = async value => page.waitForFunction(n=>document.querySelectorAll("#project-chat-queue-list li").length===n,value);
 const geometry=[], durations=[], motion=[], icons=[];
 const centered=async action=>{
   const box=await send.evaluate(node=>{
     const icon=getComputedStyle(node,"::before"), px=parseFloat;
     const dx=px(icon.left)+px(icon.marginLeft)+px(icon.width)/2-node.clientWidth/2;
     const dy=px(icon.top)+px(icon.marginTop)+px(icon.height)/2-node.clientHeight/2;
     return {action:node.dataset.action,dx,dy,size:px(icon.width),height:px(icon.height)};
   });
   assert.deepEqual(box,{action,dx:0,dy:0,size:action==="stop"?14:18,height:action==="stop"?14:18});
   icons.push(box);
 };
 const working = chat("-timeline").locator(".project-chat-content[data-working]:visible");
 for (const text of ["First","Second"]) {
   const reduced=text==="Second";
   await page.emulateMedia({reducedMotion:reduced?"reduce":"no-preference"});
   await input.fill(text);
   await page.waitForTimeout(220);
   await centered("send");
   await start();
   await input.press("Enter");
   await stop.waitFor();
   await centered("stop");
   assert.equal(await chat("-timeline").getByRole("button",{name:"停止任务"}).count(),0);
   const clock=chat("-timeline").locator('.project-chat-author[data-elapsed="live"]:visible');
   await clock.first().waitFor();
   await working.first().waitFor();
   const names=await working.first().evaluate(node=>[getComputedStyle(node).animationName,
     getComputedStyle(node,"::after").animationName,node.closest("article").dataset.role]);
   assert.deepEqual(names,reduced?["none","none","status"]:["workbench-sheen","workbench-dots","status"]);
   motion.push(names);
   const initial=await clock.first().innerText();
   assert.match(initial,/^已用时 /);
   await page.waitForFunction(initial=>Array.from(document.querySelectorAll(
     '#project-chat-timeline [data-elapsed="live"]')).some(n=>!n.hidden && n.innerText!==initial),initial);
   await wait(text);
   const frames=await end();
   const reply=chat("-timeline").locator('article[data-role="assistant"]').filter({hasText:"Received "+text});
   const duration=await reply.locator('[data-elapsed="final"]').innerText();
   assert.match(duration,/^用时 [1-9][0-9]* 秒$/);
   assert.equal(await reply.locator("time").count(),1);
   assert.equal(await clock.count(),0);
   assert.equal(await working.count(),0);
   assert.equal(await chat("-timeline").getByText("助手",{exact:true}).count(),0);
   durations.push(duration);
   const boxes=[...new Set(frames.map(r=>r.split(" ").slice(0,4).join(" ")))];
   assert.equal(boxes.length,1,JSON.stringify(boxes));
   geometry.push(boxes[0]);
 }
 await type("Burst");
 await stop.waitFor();
 assert.equal(await chat("-enqueue").count(),0);
 await input.fill("One");
 await centered("send");
 assert.equal(await send.isEnabled(),true);
 await input.fill("   ");
 await centered("stop");
 await input.fill("One");
 await input.press("Shift+Enter");
 assert.equal(await input.inputValue(),"One\n");
 await input.fill("Queued");
 await input.press("Enter");
 await centered("stop");
 await input.fill("Urgent");
 await centered("send");
 assert.equal(await send.getAttribute("title"),"发送（加入队列）");
 await send.click();
 assert.equal(await input.inputValue(),"");
 await centered("stop");
 await count(2);
 await queue.locator("li").nth(1).getByRole("button",{name:"插队"}).click();
 assert.match(await queue.locator("li").first().innerText(),/Urgent/);
 await input.fill("Keep typing");
 await wait("Urgent");
 await wait("Queued");
 await count(0);
 assert.equal(await input.inputValue(),"Keep typing");
 assert.deepEqual(sends,["First","Second","Burst","Urgent","Queued"]);
 await type("Pause");
 await stop.waitFor();
 await type("Remove");
 await type("Continue");
 await pause.click();
 await queue.getByRole("button",{name:"移除"}).first().click();
 await wait("Pause");
 await count(1);
 assert.equal(sends.at(-1),"Pause");
 await pause.click();
 await wait("Continue");
 assert.equal(sends.at(-1),"Continue");
 await type("Interrupt");
 await stop.waitFor();
 await type("Hold after stop");
 await stop.click();
 await chat("-timeline").getByText(/可能已发送|结果待核对|未发送/).first().waitFor();
 await chat("-queue-status").filter({hasText:"已暂停"}).waitFor();
 await count(1);
 assert.equal(sends.at(-1),"Interrupt");
 assert.equal(sends.length,8);
 assert.deepEqual(await chat("-timeline").locator('[data-elapsed="final"]').allInnerTexts().then(a=>a.slice(0,2)),durations);
 assert.equal(await working.count(),0);
 console.log(JSON.stringify({geometry,icons,durations,motion,sends,stopPaused:true,explicitResume:true,draftPreserved:true}));
assert.deepEqual(errors,[]); }catch(e){console.error(errors,sends,(await chat("").innerText({timeout:500}).catch(()=>"")).slice(-540));throw e;}finally{await browser.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1})