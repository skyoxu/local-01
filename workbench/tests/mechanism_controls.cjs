// AD-8/10. Exercise the real modal with the isolated saved-evidence fixture.
const assert=require("node:assert/strict");
module.exports=async function controls(page,inspection,entries){
  const table=inspection.getByRole("table");
  assert.deepEqual(await table.locator("th").allTextContents(),["序号","机制名称","明细名称","明细类型","行号","具体内容","依赖","备注"]);
  const status=inspection.getByLabel("筛选明细状态");
  for(const [name,color] of [["未决","rgb(255, 237, 237)"],["推断","rgb(255, 249, 217)"]]){
    await status.selectOption(name);
    assert.equal(await table.locator("tbody tr").first().evaluate(e=>getComputedStyle(e).backgroundColor),color);
    assert.equal(await table.locator('tbody tr:not([data-status="'+name+'"])').count(),0);
  }
  const reset=inspection.getByText("重置筛选");
  await reset.click();
  await inspection.locator(".rule-groups summary").click();
  await inspection.getByText("清空",{exact:true}).click();
  assert.equal(await table.locator("tbody tr").count(),0);
  await inspection.getByRole("checkbox").first().check();
  assert.equal(await table.locator("[data-mechanism]").count(),1);
  await inspection.getByText("完成",{exact:true}).click();
  await reset.click();
  const link=table.locator("td:nth-child(7) button").first();
  const source=link.locator("xpath=ancestor::tr");
  const id=await source.getAttribute("data-fact");
  const seq=await source.locator("td").first().innerText();
  const search=inspection.getByRole("searchbox",{name:"搜索明细"});
  await search.fill(id);
  assert.equal(await source.locator("td").first().innerText(),seq);
  const target=await link.innerText();
  await link.click();
  assert.ok((await inspection.locator(".rule-peek[open] h3").innerText()).includes(target));
  await inspection.getByText("返回明细").click();
  assert.equal(await search.inputValue(),id);
  await reset.click();
  await table.locator("td:nth-child(5) button").first().click();
  await page.keyboard.press("Escape");
  assert.equal(await table.locator("[data-fact]").count(),entries);
  const roots=await table.locator("tbody tr[data-fact]").evaluateAll(trs=>{
    const used=new Set(trs.flatMap(tr=>Array.from(tr.cells[6].children,d=>d.textContent)));
    return trs.filter(tr=>!tr.cells[6].textContent&&used.has(tr.dataset.fact)).map(tr=>tr.dataset.fact);
  });
  assert.ok(roots.length);
  const groups=await table.locator("[data-mechanism]").count();
  const graph=inspection.getByRole("tab",{name:"依赖关系图"});
  await graph.click();
  const select=inspection.getByLabel("源头明细");
  assert.deepEqual(await select.locator("option").evaluateAll(os=>os.map(o=>o.value)),roots);
  await select.selectOption(roots.at(-1));
  const nodes=inspection.locator(".rg-card");
  await nodes.first().waitFor();
  assert.ok(await nodes.count()>=2);
  assert.equal(await inspection.getByLabel("下游层数").inputValue(),"2");
  const anchor=inspection.locator(".rg-anchor");
  assert.ok((await anchor.locator(".rg-card").getAttribute("data-hint")).startsWith(roots.at(-1)+"\n"));
  await anchor.click();
  await inspection.getByRole("region",{name:"关系详情"}).waitFor();
  await inspection.getByRole("button",{name:"关闭详情"}).click();
  await inspection.getByRole("button",{name:"全局视图"}).click();
  await inspection.locator(".rg-card[data-tone=group]").first().waitFor();
  assert.equal(await nodes.count(),groups);
  await inspection.getByRole("button",{name:"全屏查看"}).click();
  assert.equal(Math.round((await inspection.boundingBox()).width),await page.evaluate(()=>window.innerWidth));
  await inspection.getByRole("button",{name:"退出全屏"}).click();
  await graph.focus();
  await page.keyboard.press("ArrowLeft");
  await table.waitFor();
  const download=inspection.getByRole("button",{name:"下载 Excel"});
  await search.fill("no_match_here");
  await download.click();
  const choice=inspection.getByRole("dialog",{name:"选择下载范围"});
  assert.equal(await choice.getByText(/下载当前筛选结果/).isDisabled(),true);
  await choice.getByText("取消").click();
  await search.fill("储物格满时显示提示");
  assert.equal(await table.locator("tbody tr").count(),1);
  for(const [scope,name] of [["all","全部下载 · 11 行"],["filtered","下载当前筛选结果 · 1 行"]]){
    await download.click();
    const pending=page.waitForEvent("download");
    await choice.getByText(name,{exact:true}).click();
    const file=await pending;
    assert.match(file.suggestedFilename(),/\.xlsx$/);
    const path=require("node:path");
    const check=require("node:child_process").spawnSync(path.resolve("runtime/venv/Scripts/python.exe"),
      ["-B","-X","utf8",path.join(__dirname,"verify_mechanism_book.py"),await file.path(),scope],{encoding:"utf8"});
    assert.equal(check.status,0,check.stderr);
    assert.equal(await table.locator("tbody tr").count(),1);
  }
  await reset.click();
};
