"""Read the actual isolated Edge downloads, including ZIP CRCs and sheet relationships."""
import sys
from xml.etree import ElementTree as ET
from zipfile import ZipFile


def inspect(path, filtered):
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        parts = {p: ET.fromstring(archive.read(p)) for p in archive.namelist()}
    book = parts["xl/workbook.xml"]
    assert [e.get("name") for e in book.findall(".//{*}sheet")] == ["机制与明细", "数值参数", "版本信息"]
    for edge in parts["xl/_rels/workbook.xml.rels"]:
        assert "xl/" + edge.get("Target") in parts and not edge.get("TargetMode")

    def rows(n):
        sheet = parts[f"xl/worksheets/sheet{n}.xml"]
        assert sheet.find(".//{*}f") is None
        assert sheet.find(".//{*}pane").get("state") == "frozen"
        assert sheet.find(".//{*}autoFilter") is not None
        return [["".join(cell.itertext()) for cell in row] for row in sheet.findall(".//{*}row")]

    rules, params, meta = rows(1), rows(2), dict(rows(3))
    assert rules[0] == ["序号", "机制名称", "明细名称", "明细类型", "行号", "具体内容", "依赖", "备注"]
    assert len(rules) == (2 if filtered else 12)
    assert params[1][:2] == ["capacity", "背包容量"]
    assert params[1][2] == ("feedback" if filtered else "cap\nfeedback")
    assert meta["来源文件"].endswith(".md") and len(meta["SHA-256"]) == 64 and meta["版本"]
    assert meta["下载范围"] == ("当前筛选结果" if filtered else "全部")
    assert meta["未提取项数"] == ("0" if filtered else "4")
    if not filtered:
        assert sum(r[2] == "未提取到信息" for r in rules) == 4
        assert "溢出的战利品怎么处理？" in rules[5][7]
    target = rules[1 if filtered else 4]
    assert target[0] == "4" and target[2] == "feedback"
    assert target[4:7] == ["7", "储物格满时显示提示", "cap"]


if __name__ == "__main__":
    inspect(sys.argv[1], sys.argv[2] == "filtered")
