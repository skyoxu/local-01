// ADR-0044. Keep creator-facing reasons independent of technical citation labels.
const test=require("node:test"),assert=require("node:assert/strict"),vm=require("node:vm");
const context={pillarOutcomes:{insufficient:"依据不足",sound:"结构清晰"}};
vm.runInNewContext(require("node:fs").readFileSync(require.resolve("../web/pillar-results.js"),"utf8"),context);
const missing={reason:"缺少可引用的支柱条目ID",outcome:"insufficient",findings:[]};
const review={aspects:{individual_validation:missing}};
test("missing pillars receive a single explanation, including legacy receipts",()=>{
  for(const index of [{},undefined]){
    const guide=context.pillarGuidance(review,index);
    assert.ok(guide.notice);
    assert.doesNotMatch(guide.notice,/ID/);
    assert.equal(guide.summary("individual_validation",missing)[1],"");
    assert.match(guide.summary("mechanic_fit",missing)[1],/机制/);
  }
});
test("one pillar cannot conflict with itself, preserve meaningful review text",()=>{
  const guide=context.pillarGuidance(review,{one:{}});
  assert.equal(guide.summary("cross_pillar_conflicts",missing)[0],"不适用");
  assert.equal(guide.summary("individual_validation",{outcome:"sound",reason:"Clear"})[1],"Clear");
});
