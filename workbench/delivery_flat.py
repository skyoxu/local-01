"""ADR-0032/35. Archive v3, deterministic views of the portable H1 evidence only."""

from html import escape
from io import BytesIO
import json
from zipfile import ZipFile, ZipInfo

from . import handoff_package as package

GUIDES = ("README.md", "mechanics.md", "pillars.md", "verification.md")
ROLES = {"gdd.md": "游戏设计稿", "brief.md": "游戏简报", "design.md": "视觉设计",
         "experience.md": "交互体验", "domain-research.md": "公开研究",
         "decision-log.md": "设计决定", "epics.md": "设计拆分", "narrative-design.md": "叙事设计"}
ASPECTS = {"individual_validation": "逐项核对支柱", "whole_set_coverage": "整体覆盖",
           "cross_pillar_conflicts": "支柱间的冲突", "mechanic_fit": "机制与支柱的匹配",
           "additional_pillar": "补充支柱", "proposed_rewrite": "建议改写"}
LAYERS = {"G1": "文档结构与引用", "G2": "数值与单位一致性", "G3": "规则分支与场景", "G4": "数值叠加与复算"}
CHECKS = {"B1": "初始化", "B2": "循环与恢复", "B3": "规则冲突", "B4": "必要目标可达性", "B5": "运行中软锁", "B6": "必要资源"}
STATUS = {"scoped": "已建模范围内通过", "pass": "通过", "not_applicable": "不适用", "block": "阻塞", "warning": "待验证",
          "explicit": "原文", "inferred": "推断", "pending": "未决", "covered": "已覆盖",
          "no_gap": "未发现缺口", "issue": "建议核对", "mixed": "部分匹配", "tension": "存在分歧", "proposed": "建议改写"}


def status(value):
    return STATUS.get(value, plain(value)) if isinstance(value, str) else plain(value)


def layout(files, root):
    reserved = (*GUIDES, package.MANIFEST, package.DECISION, package.PORTFOLIO)
    taken = {name.casefold() for name in reserved}
    paths = {}
    for key in sorted(files, key=lambda k: (k != root, k)):
        leaf = files[key]["filename"].rsplit("/", 1)[-1]
        package.validate_member_path(leaf)
        name = leaf
        index = 1
        while name.casefold() in taken:
            index += 1
            name = f"{index}-{leaf}"
            if len(name.encode("utf-16-le")) > 510:
                name = f"{index}-{key[:16]}-{leaf[-100:]}"
        taken.add(name.casefold())
        paths[key] = name
    package.unique_member_paths([*reserved, *paths.values()])
    return paths


def plain(value):
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    text = escape(" ".join(str("—" if value is None or value == "" else value).split()), quote=False)
    return "".join("\\" + c if c in "\\[]*_|#\x60" else c for c in text)


def guide(receipt, files, paths, links, pins):
    lines = ["# Local 01 交付包", "", f"本次签认于 {receipt['confirmed_utc']}，共 {len(files)} 份原件。",
             f"请先阅读 {plain(paths[receipt['root_id']])}，再结合下列资料核对原型。", "",
             "## 签认原件", "", "| 包内文件 | 用途 | 来源文件 |", "| --- | --- | --- |"]
    for key, name in paths.items():
        item = files[key]
        role = "游戏设计稿" if key == receipt["root_id"] else "引用附件" if item["kind"] == "attachment" else (
            ROLES.get((item.get("native_name") or "").lower(), "上游来源" if item["kind"] == "provenance" else "关联材料"))
        lines.append(f"| {plain(name)} | {role} | {plain(item['filename'])} |")
    lines.extend(["", "只包含本次 H1 确认的原件。其他修订、未选候选、未关联的研究和聊天记录均不在包内。"])
    inherited = [pin for _, pin in sorted(pins.items()) if pin.get("inheritance")]
    if inherited:
        lines += ["", "## 同一工作稿沿用的材料", "", "下列原件保留早期修订的出处，已随本次设计稿参与交付预审。", ""]
        for pin in inherited:
            trace = pin["inheritance"]
            source = next(m for m in trace["members"] if m["version_id"] == trace["origin"])
            labels = "、".join(plain(paths[m["version_id"]]) for m in pin["files"])
            lines.append(f"- {labels} · 来源 {plain(source['filename'])} · 修订 {trace['origin'][:12]}")
    native = {f.get("native_name") for f in files.values()}
    if not {"DESIGN.md", "EXPERIENCE.md"} <= native:
        lines.append("本次未签入独立的视觉与交互文件，请查阅设计稿中的相关内容。")
    if "domain-research.md" not in native:
        lines.append("本次签认清单中没有独立的公开研究报告。")
    lines += ["", "## 阅读资料", "", "以下三份文档由签认时的证据生成，不会重新调用模型。",
              "", "- mechanics.md 记录玩家操作、规则、明细、依赖和出处。",
              "- pillars.md 汇总各类设计支柱建议。",
              "- verification.md 汇总各阶段核验、原型可执行性和交付预审。",
              "", "## 供工具核对的文件", "",
              "- decision.json 保存 H1 签认回执、签认时间、版本和确认的原件清单。",
              "- portfolio.json 保存材料来源、选材关系、机制、支柱、核验、预审证据和决定的完整可移交记录。",
              "- manifest.json 列出包内材料的大小、SHA-256 和引用对应关系，用于发现缺失或改动。",
              "", "请原样保留 ZIP。可在新版工作台目录运行 python local01_cli.py inspect-handoff 交付包.zip 核对。"]
    if links:
        lines += ["", "## 原文引用对照", "", "原件字节未修改。原文含子目录或重名时，请按本表查找文件。", ""]
        for row in links:
            lines.append(f"- {plain(row['from_member'])} 第 {row['line']} 行 · {plain(row['target'])} → {plain(row['member'])}")
    return lines


def mechanics(data):
    lines = ["# 玩家操作与规则", ""]
    for item in data.get("mechanisms", []):
        lines += [f"## {plain(item.get('title'))} · {plain(item['id'])}", ""]
        for fact in item.get("facts", []):
            refs = "、".join(f"{s.get('name', '')} 第 {s.get('line', '?')} 行" for s in fact.get("sources", []))
            lines.append(f"- {plain(fact.get('id'))} · {status(fact.get('status'))} · {plain(fact.get('detail'))}")
            if refs:
                lines.append(f"  - 出处 · {plain(refs)}")
            if fact.get("depends_on"):
                lines.append(f"  - 依赖 · {plain(fact['depends_on'])}")
        if item.get("pending_facts"):
            lines.append(f"- 待核对 · {plain(item['pending_facts'])}")
        lines.append("")
    return lines


def pillars(data):
    lines = ["# 设计支柱建议", ""]
    for key, row in sorted(data.get("evaluation", {}).get("aspects", {}).items()):
        lines += [f"## {ASPECTS.get(key, plain(key))} · {status(row.get('outcome'))}", "", plain(row.get("reason")), ""]
        for finding in row.get("findings", []):
            lines.append("- " + " · ".join(plain(finding[k]) for k in ("direction", "reason", "candidate_wording")
                                           if finding.get(k)))
        lines.append("")
    return lines


def views(receipt, record, files, paths, links):
    evidence = record["evidence"]
    combo = evidence["report"]["combination"]
    binding, review = evidence["binding"], evidence["preflight"]
    checks = ["# GDD 各阶段核验", ""]
    for key, label in LAYERS.items():
        layer = binding["layers"][key]
        checks.append(f"- {key} {label} · {status(layer['status'])} · {len(layer.get('findings', []))} 条记录")
    checks += ["", "## 原型可执行性", ""]
    analysis = binding.get("prototype", {}).get("analysis") or {}
    for key, item in sorted(analysis.get("checks", {}).items()):
        label = ("已走通开局" if key == "B1" else "已找到路径") if item == "observed" else status(item)
        checks.append(f"- {CHECKS.get(key, plain(key))} · {label}")
    if "steps_total" in analysis:
        checks += ["", f"已走通 {analysis['steps_traversed']} / {analysis['steps_total']} 条转移规则。待验证项仍需试玩核对。"]
    if not analysis:
        checks.append("本次快照未记录独立分析。")
    checks += ["", "## 交付预审", "", f"已通过，核对了 {review['covered']} / {review['pairs']} 组材料。",
               "", "完整核验结果、例外和后续决定见 portfolio.json。"]
    pages = [guide(receipt, files, paths, links, binding["pins"]), mechanics(combo["mechanics"]), pillars(combo["pillars"]), checks]
    return {name: ("\n".join(page).strip() + "\n").encode() for name, page in zip(GUIDES, pages)}


def archive_bytes(payloads):
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for path in [*sorted(set(payloads) - {package.MANIFEST}), package.MANIFEST]:
            info = ZipInfo(path)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, payloads[path])
    return output.getvalue()


def description(item):
    return dict(role=item["kind"], version_id=item["version_id"], original_name=item["filename"],
                encoding=item["encoding"], size_bytes=item["size_bytes"], sha256=item["sha256"])
