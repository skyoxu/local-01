// 10.1. Real Studio in an isolated, ticket-paired Edge profile. Native replies are controlled.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
const stream=input[Symbol.asyncIterator]();
const next=async phase=>{
  if(phase)process.stdout.write(phase+"\n");
  return JSON.parse((await stream.next()).value);
};

async function run(){
  const sample=await next();
  const context=await chromium.launchPersistentContext(sample.profile,{
    channel:"msedge",headless:true,chromiumSandbox:true,viewport:{width:1540,height:960}});
  const page=await context.newPage();
  const at=selector=>page.locator(selector);
  const button=name=>page.getByRole("button",{name,exact:true});
  const text=(where,content)=>at(where).getByText(content,{exact:false}).last().waitFor();
  const folder=name=>at('.ls-folder button[title="'+name+'"]');
  const thread=name=>at('.ls-inside button[title="'+name+'"]');
  const selected=id=>page.waitForFunction(id=>studioNavigation().thread===id &&
    !document.querySelector("#project-chat-threads").disabled,id);
  const settled=()=>page.waitForFunction(()=>!Object.keys(sessionStorage).some(k=>k.startsWith("local01.unsaved.")));
  const main="#project-chat",child=main+"-child";
  const errors=[],controls=[];
  page.setDefaultTimeout(10000);
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",req=>{
    if(req.url().endsWith("/execution/control"))controls.push(req.postDataJSON());
  });
  async function open(){
    await folder("Harbor").click();
    await at("#project-chat-threads:enabled").waitFor({state:"attached"});
    await at(".ls-artifacts").waitFor();
    await at(".ls-summary").waitFor();
  }
  async function navigation(){
    const action=async(name,item,rename)=>{
      await button(name).click();
      await page.getByRole("menuitem",{name:item,exact:true}).click();
      if(rename){
        await page.getByLabel("新名称").fill(rename);
        await at('.ls-prompt button[type=submit]').click();
      }
    };
    const picker=page.getByRole("dialog",{name:"选择已有项目"});
    const add=picker.getByRole("button",{name:"新建项目",exact:true});
    await button("新聊天").click();
    await picker.getByText("暂无项目，请先新建项目。").waitFor();
    await add.click();
    await at("#new-project-dialog").waitFor();
    const offsets=await at(".research-options label").evaluateAll(rows=>rows.map(row=>{
      const center=node=>{const rect=node.getBoundingClientRect();return rect.y+rect.height/2};
      return Math.abs(center(row.firstElementChild)-center(row.lastElementChild));
    }));
    assert.equal(offsets.length,2);
    assert.ok(offsets.every(n=>n<=1));
    const font=await at(".ls-nav").evaluate(el=>getComputedStyle(el).fontSize);
    assert.equal(font,"14px");
    await at("#project-name").fill("Sample");
    await at("#project-start-research").check();
    await at("#create-project").click();
    await folder("Sample").waitFor();
    await at("#project-chat-send:enabled").waitFor();
    assert.equal(await at("#project-chat-mode-label").isVisible(),false);
    assert.equal(await at("#project-chat-next-action").innerText(),"填写公开研究主题");
    assert.equal(await at("#project-chat-text").inputValue(),"");
    await at("#project-chat-next-action").click();
    assert.equal(await at("#project-chat-mode-name").innerText(),"公开研究");
    await at("#project-chat-mode-exit").click();
    assert.equal(await at("#project-chat-mode-label").isVisible(),false);
    await at(main+"-text").fill("你是谁，你能做什么？");
    assert.equal(await at(main+"-mode-label").isVisible(),false);
    await at(main+"-send").click();
    await text(main+"-timeline","我是 Local 01");
    assert.match(await at(main+"-timeline .project-chat-content").last().innerText(),/^建议先进行公开研究/);
    assert.equal(await at(main+"-mode-name").innerText(),"开始GDD创作");
    assert.match(await at(main+"-guide-text").innerText(),/^建议先进行公开研究/);
    assert.equal(await at("#guide-brief-row").isVisible(),false);
    assert.equal(await at(main+"-guide button").count(),0);
    assert.equal(await at(main+"-next-action").isVisible(),false);
    const research=at(main+" .chat-actions").getByRole("button",{name:"公开研究",exact:true});
    const hint=await at(main+"-guide-text").boundingBox(),nextBox=await research.boundingBox();
    assert.ok(nextBox.y>=hint.y+hint.height-1);
    await at(main+"-text").fill("我要如何开始工作？");
    await at(main+"-send").click();
    await text(main+"-timeline","先用游戏简报");
    const widths=async()=>Promise.all([".ls-nav",".ls-summary"].map(async sel=>Math.round((await at(sel).boundingBox()).width)));
    const drag=async(name,delta)=>{
      const handle=at('.ls-split[aria-label="'+name+'"]');
      const pos=await handle.boundingBox(),x=pos.x+pos.width/2,y=pos.y+50;
      await page.mouse.move(x,y);
      await page.mouse.down();
      await page.mouse.move(x+delta,y,{steps:6});
      await page.mouse.up();
    };
    assert.deepEqual(await widths(),[300,300]);
    await drag("调整侧栏宽度",-55);
    await drag("调整详情宽度",-95);
    const adjusted=await widths();
    assert.ok(Math.abs(adjusted[0]-245)<2 && Math.abs(adjusted[1]-395)<2,JSON.stringify(adjusted));
    await button("收起侧栏").click();
    await button("展开侧栏").click();
    await button("关闭摘要").click();
    await at(".ls-summary").waitFor({state:"hidden"});
    await button("对话摘要").click();
    assert.deepEqual(await widths(),adjusted);
    const desktop=page.viewportSize();
    await page.setViewportSize({width:800,height:desktop.height});
    await at(".ls-full .ls-summary").waitFor();
    await page.setViewportSize({width:1280,height:desktop.height});
    await at('.ls-split[aria-label="调整详情宽度"]').waitFor();
    const layoutSettled=()=>page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true)))));
    await layoutSettled();
    assert.deepEqual(await widths(),adjusted);
    await page.setViewportSize(desktop);
    await page.waitForFunction(()=>document.querySelector(".ls-frame").clientWidth>1400);
    await layoutSettled();
    assert.deepEqual(await widths(),adjusted);
    await settled();
    await page.reload();
    await folder("Sample").waitFor();
    await at(main+"-send:enabled").waitFor();
    await text(main+"-timeline","我是 Local 01");
    assert.equal(await at(main+"-mode-name").innerText(),"开始GDD创作");
    assert.equal(await at(main+"-timeline [data-operation-id]").count(),0);
    await at(main+"-mode-exit").click();
    await settled();
    assert.deepEqual(await widths(),adjusted);
    await action("项目菜单 · Sample","置顶");
    await folder("Sample").locator(".ls-mark").waitFor();
    const journal=at("#studio-activity");
    const finished=label=>journal.locator('[data-state="completed"]').filter({hasText:label}).first().waitFor();
    await finished("新建项目");
    await finished("「Sample」项目置顶完毕");
    await journal.locator('[data-state="starting"]').filter({hasText:"「Sample」项目置顶中…"}).first().waitFor();
    assert.equal(await at(".ls-summary > .ls-activity:last-child").count(),1);
    assert.equal(await at(".ls-activity :is(button,a,[role=button])").count(),0);
    assert.equal(await journal.evaluate(el=>getComputedStyle(el).overflowY),"auto");
    assert.doesNotMatch(await journal.innerText(),/你是谁|如何开始工作/);
    await at(".ls-activity-alert").click();
    assert.ok(await journal.evaluate(el=>document.activeElement===el));
    await at(".ls-activity-alert").waitFor({state:"hidden"});
    await action("项目菜单 · Sample","重命名","Sample renamed");
    await action("项目菜单 · Sample renamed","删除");
    await at("#remove-project-dialog").waitFor();
    assert.match(await at("#remove-project-note").innerText(),/文件|目录/);
    await at("#confirm-remove-project").click();
    await button("项目菜单 · Sample renamed").waitFor({state:"hidden"});
    await button("新聊天").click();
    await add.click();
    await at("#cancel-project").click();
    await add.waitFor();
    await page.keyboard.press("Escape");
    const {main:id}=await next("removed");
    await page.reload();
    await folder("Harbor").waitFor();
    const recent=await at(".ls-recent button").allInnerTexts();
    assert.deepEqual(recent,["Recent","Anchor"]);
    await button("新聊天").click();
    await add.waitFor();
    assert.equal((await picker.locator(".ls-pick button").allInnerTexts()).at(-1),"新建项目");
    for(const cancel of ["button","escape","create"]){
      await add.click();
      await at("#new-project-dialog").waitFor();
      assert.equal(await picker.count(),0);
      assert.ok(await at("#project-name").evaluate(el=>el===document.activeElement));
      if(cancel==="button")await at("#cancel-project").click();
      else if(cancel==="escape")await page.keyboard.press("Escape");
      else{
        await at("#project-name").fill("From picker");
        await at("#project-skip-research").check();
        await at("#create-project").click();
        await folder("From picker").waitFor();
        assert.equal(await picker.count(),0);
        await action("项目菜单 · From picker","删除");
        await at("#confirm-remove-project").click();
        await folder("From picker").waitFor({state:"hidden"});
        await button("最近会话 · 新建会话").click();
      }
      await add.waitFor();
    }
    await at('.ls-pick button[title=Harbor]').click();
    await thread("Anchor").waitFor();
    await folder("Harbor").click();
    await thread("Anchor").waitFor({state:"hidden"});
    await folder("Harbor").click();
    await thread("Anchor").click();
    await selected(id);
    await text(main+"-timeline","Later text");
    for(const region of [".ls-nav",main+"-timeline",".ls-summary"])await at(region).waitFor();
    assert.deepEqual(await widths(),adjusted);
    const draft="Preserve this draft when opening the picker";
    await at(main+"-text").fill(draft);
    await button("新聊天").click();
    await add.waitFor();
    assert.equal(await page.evaluate(()=>studioNavigation().active),undefined);
    assert.equal(await at('.ls-tree [aria-current=true]').count(),0);
    await page.keyboard.press("Escape");
    await at(main).waitFor({state:"hidden"});
    await settled();
    await page.reload();
    await folder("Harbor").waitFor();
    assert.equal(await page.evaluate(()=>studioNavigation().active),undefined);
    await button("新聊天").click();
    await at('.ls-pick button[title=Clock]').click();
    await selected(null);
    assert.equal(await page.evaluate(()=>studioNavigation().selectedName),"Clock");
    await button("最近会话 · 新建会话").click();
    await add.waitFor();
    assert.equal(await page.evaluate(()=>studioNavigation().active),undefined);
    await page.keyboard.press("Escape");
    await button("新建会话 · Harbor").click();
    await selected(null);
    assert.equal(await page.evaluate(()=>studioNavigation().selectedName),"Harbor");
    assert.equal(await picker.count(),0);
    await thread("Anchor").click();
    await selected(id);
    await finished("打开新会话");
    await finished("删除项目");
    await finished("重命名项目");
    assert.doesNotMatch(await at(".ls-summary").innerText(),/已加载消息摘录|Stored answer|Later text/);
    await page.waitForFunction(value=>document.querySelector("#project-chat-text").value===value,draft);
    await text(main+"-timeline","Later text");
    await page.keyboard.press("Control+k");
    await at(".ls-find input").fill("Recent");
    await text(".ls-find","Recent");
    await at(".ls-find input").fill("Later text");
    await text(".ls-find","Later text");
    await page.keyboard.press("Escape");
    await action("会话菜单 · Anchor","置顶");
    await at('.ls-inside button[aria-pressed=true]').waitFor();
    await action("会话菜单 · Anchor","重命名","Original");
    await thread("Original").waitFor();
    await finished("会话置顶完毕");
    await finished("重命名会话");
    const actions=at(".chat-reply-actions").first();
    await actions.locator("time").waitFor();
    await actions.locator('button[title=复制]').waitFor();
    await actions.locator('button[title="在新聊天中创建分支"]').click();
    const fork=thread("分支-Original");
    await fork.locator('svg:first-child[aria-label="分支会话"]').waitFor();
    await text(main+"-timeline","Stored answer");
    assert.doesNotMatch(await at(main+"-timeline").innerText(),/Later text|Public scope/);
    const group=name=>page.getByRole("group",{name:name+" 的会话",exact:true}).locator(".ls-item");
    assert.equal(await group("Harbor").count(),2);
    assert.equal(await group("Clock").count(),1);
    assert.equal(await button("子智能体").count(),0);
    await next("forked");
    await action("会话菜单 · 分支-Original","删除");
    await at('.ls-prompt button[type=submit]').click();
    await fork.waitFor({state:"hidden"});
    await finished("删除会话");
    await finished("创建分支会话");
    return {font,offsets,recent,adjusted,researchPreferenceStartsInChat:true,alwaysPick:true,clearOnCancel:true,pickerDraftPreserved:true,pickerCreate:true,pickerCancel:true,projectRemovedFilesPreserved:true,branchAnchor:"seed-A",inherited:1};
  }
  async function evidence(){
    await open();
    const steps=()=>at("#project-flow li").evaluateAll(items=>items.map(el=>({
      step:el.dataset.step,number:el.querySelector(".flow-number").textContent,
      width:el.querySelector(".flow-icon").getBoundingClientRect().width,
      lamp:getComputedStyle(el.querySelector(".flow-icon")).backgroundColor,status:el.dataset.status})));
    const check=async keys=>{
      const items=await steps();
      assert.deepEqual(items.map(x=>x.step),keys);
      assert.ok(items.every((x,i)=>x.number===i+1+"." && x.width===12));
      return items;
    };
    const base=["brief","draft","mechanics","direction","review","sign","export"];
    const initial=await check(base);
    assert.ok(initial.every(row=>row.status==="waiting"));
    assert.equal(await at("#flow-summary button[data-reason]").count(),3);
    assert.ok(initial.every(x=>x.lamp==="rgb(168, 175, 185)"));
    const headings=at(".ls-navbody .ls-section");
    assert.deepEqual(await headings.allTextContents(),["近期会话","项目列表","项目流程"]);
    for(const el of await headings.all()){
      await el.click();
      assert.equal(await el.evaluate(e=>e.parentElement.open),false);
      await el.click();
      assert.equal(await el.evaluate(e=>e.parentElement.open),true);
    }
    assert.equal(await at(".ls-item>button:first-child").first().evaluate(e=>getComputedStyle(e).paddingBlock),"8px");
    const rows=at("#flow-summary button, .ls-delivery button.delivery-action");
    await rows.nth(2).locator('svg[aria-hidden=true]').waitFor();
    for(const row of await rows.all()){
      const box=await row.boundingBox();
      const alignment=await row.evaluate(el=>{
        const icon=el.querySelector('svg').getBoundingClientRect(),range=document.createRange();
        range.selectNode(Array.from(el.childNodes).find(n=>n.nodeType===Node.TEXT_NODE));
        const text=range.getBoundingClientRect();
        return icon.right<text.left&&Math.abs(icon.top+icon.height/2-text.top-text.height/2)<4;
      });
      assert.ok(alignment&&box.height>=44);
      await row.hover({position:{x:box.width-9,y:box.height/2}});
      await page.waitForFunction(el=>getComputedStyle(el).backgroundColor==="rgb(213, 217, 222)",await row.elementHandle());
      assert.ok(await row.isEnabled());
      assert.ok(await row.getAttribute("data-reason"));
    }
    await page.mouse.move(2,2);
    await page.waitForFunction(el=>getComputedStyle(el).backgroundColor==="rgb(228, 230, 233)",await rows.last().elementHandle());
    const actions=await at("#flow-summary button").evaluateAll(items=>items.map(el=>({
      top:el.getBoundingClientRect().top,bottom:el.getBoundingClientRect().bottom,
      color:getComputedStyle(el).color,bg:getComputedStyle(el).backgroundColor,label:el.innerText,title:el.title})));
    assert.deepEqual(actions.map(x=>x.label),["交付预审","创作者签认（H1）","导出交付包"]);
    assert.ok(actions.every((x,i)=>x.title && x.color==="rgb(17, 17, 17)" && x.bg==="rgb(228, 230, 233)" &&
      (!i || x.top>actions[i-1].bottom)));
    assert.equal(await at(".ls-delivery:visible").count(),0);
    const tip=at(".ls-summary-tip");
    const writes=[];
    const record=req=>{
      if(/delivery\/(select|preflight|confirm|export)$/.test(new URL(req.url()).pathname))writes.push("delivery");
    };
    page.on("request",record);
    for(const row of await rows.all()){
      await row.click();
      await tip.waitFor();
      assert.equal(await tip.count(),1);
      assert.equal(await tip.innerText(),await row.getAttribute("title"));
      assert.ok((await tip.boundingBox()).y<50);
    }
    const icon=tip.locator(".ls-tip-content > svg.lucide-circle-x");
    await icon.waitFor();
    assert.equal(await icon.locator("circle").evaluate(el=>getComputedStyle(el).fill),"rgb(227, 52, 57)");
    assert.ok((await icon.boundingBox()).x<(await tip.locator(".ls-tip-content > span").boundingBox()).x);
    const firstTip=await tip.elementHandle();
    const timer=await tip.evaluate(el=>{
      const effect=el.getAnimations()[0].effect;
      return [effect.getTiming().delay,effect.getTiming().duration,effect.getKeyframes().at(-1).opacity];
    });
    assert.deepEqual(timer,[5000,260,"0"]);
    await rows.first().click();
    assert.equal(await firstTip.evaluate(el=>el.isConnected),false);
    assert.ok(await tip.evaluate(el=>el.getAnimations()[0].currentTime<1000));
    const content=tip.locator(".ls-tip-content");
    assert.equal(await content.evaluate(el=>getComputedStyle(el).animationName),"ls-tip-shake");
    assert.equal(await content.evaluate(el=>getComputedStyle(el).animationDuration),"0.28s");
    await page.emulateMedia({reducedMotion:"reduce"});
    assert.equal(await content.evaluate(el=>getComputedStyle(el).animationName),"none");
    await page.emulateMedia({reducedMotion:"no-preference"});
    await tip.waitFor({state:"detached",timeout:7200});
    page.off("request",record);
    assert.deepEqual(writes,[]);
    assert.equal(await at("[data-root-choice]").count(),0);
    const displayed=v=>at('.ls-evidence[data-version="'+v+'"] [data-job=mechanics][data-state=completed]').waitFor();
    const alert=v=>at('.ls-evidence-note[data-result="'+v+'"]').waitFor();
    await at(".ls-summary .ls-row").first().click({position:{x:9,y:9}});
    const first=await next("idle");
    await at(".ls-summary #rule-checks[open]").waitFor();
    const active=at('#project-flow [data-step=mechanics][data-status=active] .flow-icon');
    await active.waitFor();
    await at('#studio-activity [data-state=running]').filter({hasText:'机制提取'}).first().waitFor();
    const lamp=await active.evaluate(el=>getComputedStyle(el).backgroundColor);
    assert.equal(lamp,"rgb(22, 134, 76)");
    const done=await at('#project-flow [data-step=brief][data-status=done] .flow-title')
      .evaluate(el=>[getComputedStyle(el).textDecorationLine,getComputedStyle(el).color]);
    assert.deepEqual(done,["line-through","rgb(104, 115, 110)"]);
    // AD-10/11. Keep the real running job visible before an eligible combination exists.
    await at('#flow-summary [data-action=review][data-reason*="机制"]').waitFor();
    await at('#flow-summary [data-action=review]').click();
    await tip.filter({hasText:"机制"}).waitFor();
    assert.equal(await at(".ls-delivery:visible, [data-root-choice]").count(),0);
    await page.waitForFunction(color=>getComputedStyle(document.querySelector(
      '#project-flow [data-step=mechanics][data-status=active] .flow-icon')).backgroundColor===color,lamp);
    const selectedRunning = lamp;
    assert.equal(await at("#flow-summary button[data-reason]").count(),3);
    await button("关闭摘要").click();
    await next("active");
    await at("#studio-summary-toggle").click();
    await at('.ls-delivery[data-root="'+first.version+'"]').waitFor();
    await displayed(first.version);
    await at('#studio-activity [data-state=completed]').filter({hasText:'机制提取'}).first().waitFor();
    const draft=at(main+"-text");
    await draft.fill("Keep draft");
    await draft.evaluate(el=>el.setSelectionRange(1,4));
    const typing=await next("typing");
    await alert(typing.version);
    const selection=await draft.evaluate(el=>[el===document.activeElement,el.value,el.selectionStart,el.selectionEnd]);
    assert.deepEqual(selection,[true,"Keep draft",1,4]);
    assert.equal(await at(".ls-evidence:visible,.ls-artifacts:visible").count(),0);
    await button("查看本稿核验").click();
    await displayed(first.version);
    assert.equal(await at("#rule-check-source:visible").count(),0);
    assert.equal(await at(".ls-delivery").getAttribute("data-root"),first.version);
    await button("返回项目目录").click();
    await at('.ls-delivery[data-root=""]').waitFor({state:'attached'});
    await button("关闭摘要").click();
    const closed=await next("closed");
    await alert(closed.version);
    assert.equal(await at(".ls-summary").count(),0);
    await button("查看新核验").click();
    await displayed(closed.version);
    await at(main+"-mode-toggle").click();
    await at(main+"-mode-design").click();
    assert.equal(await at("#guide-draft-row").isVisible(),false);
    await draft.fill("");
    await at('#project-flow [data-step=draft]').click();
    for(const {version} of [first,typing]){
      await button("切换设计稿").click();
      await page.getByRole("dialog",{name:"使用哪份 GDD？"}).locator("[data-version='"+version+"']").click();
      await displayed(version);
      const meta=at("#flow-summary .ls-identifier");
      await meta.locator("code").filter({hasText:version}).waitFor({state:"attached"});
      assert.ok(!((await at("#flow-summary").innerText()).includes(version.slice(0,12))));
      await meta.locator("summary").click();
      assert.equal(await meta.locator("code").innerText(),version);
      await meta.locator("summary").click();
    }
    await at("#project-view > summary").click();
    await at("#project-chat-action-options > summary").click();
    await at("#narrative-start").click();
    await at('#project-flow [data-step=narrative]').waitFor();
    const expanded=await check([...base.slice(0,3),"narrative",...base.slice(3)]);
    return {initial,expanded,first,typing,closed,selection,lamp,done,selectedRunning,scopedEvidence:true};
  }
  async function restored(){
    await selected(sample.main);
    await at('#project-chat[data-right=closed]').waitFor();
    await text(main+"-timeline","Main final");
    assert.equal(await at(main+"-text").inputValue(),"");
    assert.equal(await at(".ls-summary").count(),0);
    assert.equal(await at(main+"-children").isVisible(),false);
  }
  async function restart(){
    await restored();
    await button("子智能体").click();
    await text(child+"-timeline","Before final");
    assert.equal(await at(child+"-text").inputValue(),"");
    assert.equal(controls.length,0);
    return {restoredClosed:true,drafts:["",""],tab:await at(main+"-child-title").innerText()};
  }
  async function streams(){
    await open();
    await selected(sample.main);
    const root=at(main+"-timeline"),side=at(child+"-timeline");
    const ctl=name=>side.getByRole("button",{name,exact:true});
    const fill=(prefix,s)=>at(prefix+"-text").fill(s);
    const drafts=()=>Promise.all([main,child].map(prefix=>at(prefix+"-text").inputValue()));
    const attach=async prefix=>{
      const file=at(prefix+"-attachment-file");
      await file.setInputFiles({name:"bad.pdf",mimeType:"application/pdf",buffer:Buffer.from("bad")});
      await text(prefix+"-attachment-note","只接受");
      await file.setInputFiles({name:"good.txt",mimeType:"text/plain",buffer:Buffer.from("sample")});
      await text(prefix+"-attachment-name","good.txt");
      await at(prefix+"-attachment-clear").click();
      await at(prefix+"-attachment").waitFor({state:"hidden"});
    };
    const submit=async(prefix,value)=>{
      await fill(prefix,value);
      await at(prefix+"-send").click();
    };
    await at(main+"-mode-toggle").click();
    assert.deepEqual(await at(main+"-mode-options button").allInnerTexts(),["上传 TXT","开始GDD创作","公开领域研究"]);
    await at(main+"-mode-design").click();
    await at(main+"-mode-exit").click();
    assert.ok(!await at(main+"-mode-label").isVisible());
    await attach(main);
    await button("子智能体").click();
    await page.getByRole("tab",{name:/Public scope/}).click();
    for(const suffix of ["-children-close","-child-hide"])assert.equal(await at(main+suffix).isVisible(),false);
    const ask=at("#project-chat-child-upload + #project-chat-ask-child");
    assert.equal(await ask.innerText(),"在主会话讨论");
    const plusBox=await at(child+"-upload").boundingBox(),askBox=await ask.boundingBox();
    assert.ok(askBox.x>=plusBox.x+plusBox.width&&Math.abs(plusBox.y-askBox.y)<7);
    await at(main+"-ask-child").click();
    const plain=async prefix=>assert.deepEqual(await at(prefix+"-text").evaluate(el=>{
      const style=getComputedStyle(el);
      return [el===document.activeElement,style.outlineStyle,style.borderTopWidth,style.boxShadow];
    }),[true,"none","0px","none"]);
    await plain(main);
    await at(main+"-reference-clear").click();
    await at("#project-chat-ask-child + #project-chat-discussion").click();
    await plain(child);
    await attach(child);
    await submit(main,"Main sample");
    await text(main+"-timeline","Main part one");
    await submit(child,"Child sample");
    await text(child+"-timeline","Child part one");
    await settled();
    const partial=async suffix=>{
      const parts=[];
      for(const [parent,tag] of [[root,"Main"],[side,"Child"]]){
        const line=parent.getByText(tag+" part one"+suffix,{exact:true}).last();
        await line.waitFor();
        parts.push(await line.innerText());
      }
      assert.doesNotMatch(await root.innerText(),/Child part/);
      assert.doesNotMatch(await side.innerText(),/Main part/);
      return parts;
    };
    const one=await partial("");
    await fill(main,"main keeper");
    await fill(child,"child keeper");
    assert.ok(await at(child+"-send").isDisabled());
    assert.equal(await at(main+"-send").getAttribute("data-action"),"stop");
    await button("子智能体").click();
    await at(".ls-summary").waitFor();
    await button("子智能体").click();
    await text(child+"-timeline","Child part one");
    await at(main+"-right-close").click();
    await at('#project-chat[data-right=closed]').waitFor();
    await button("子智能体").click();
    assert.deepEqual(await drafts(),["main keeper","child keeper"]);
    await ctl("停止任务").click();
    const pair=await next("first");
    const two=await partial(" and two");
    assert.ok(await ctl("确认停止").evaluate(node=>node===document.activeElement));
    await side.locator('[data-task-id="'+pair.child.task+'"]').last().waitFor();
    await root.locator('[data-task-id="'+pair.main.task+'"]').last().waitFor();
    await page.keyboard.press("Enter");
    await ctl("核对原结果").waitFor();
    assert.ok(!await ctl("重试原任务").isVisible());
    await at(main+'-send[data-action="stop"]:enabled').waitFor();
    await next("stopped");
    await ctl("核对原结果").click();
    await text(child+"-timeline","Child final");
    await next("recovered");
    await text(main+"-timeline","Main final");
    assert.doesNotMatch(await root.innerText(),/Child final/);
    assert.doesNotMatch(await side.innerText(),/Main final/);
    assert.deepEqual(await drafts(),["main keeper","child keeper"]);
    await submit(child,"Before sample");
    await text(child+"-timeline","已连接原生会话");
    await ctl("停止任务").click();
    await ctl("确认停止").click();
    await ctl("重试原任务").waitFor();
    assert.ok(!await ctl("核对原结果").isVisible());
    const unsent=await next("unsent");
    await ctl("重试原任务").click();
    await text(child+"-timeline","Before final");
    assert.deepEqual(controls.map(c=>c.action),["stop","reconcile","stop","retry_unsent"]);
    controls.forEach((control,index)=>{
      const target=index<2?pair.child:unsent.child;
      assert.equal(control.task_id,target.task);
      assert.equal(control.operation_id,target.operation);
      assert.equal(control.generation,0);
    });
    await fill(child,"");
    await fill(main,"");
    await at(main+"-right-close").click();
    await settled();
    await next("restore");
    await folder("Clock").click();
    await page.waitForFunction(other=>studioNavigation().active===other,sample.other);
    await thread("Anchor").click();
    await restored();
    await page.reload();
    await restored();
    return {one,two,final:["Main final","Child final","Before final"],preserved:["main keeper","child keeper"],
      attachments:["TXT","rejected PDF"],controls:controls.map(({action,generation})=>({action,generation}))};
  }

  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at("#live-studio .ls-nav").waitFor();
    const result=await ({navigation,evidence,streams,restart})[sample.stage]();
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify(result));
  }catch(err){
    console.error(err,errors,(await at("body").innerText()).slice(-950));
    process.exitCode=1;
  }finally{
    await context.close();
    input.close();
  }
}
run().catch(e=>{console.error(e);input.close();process.exitCode=1});
