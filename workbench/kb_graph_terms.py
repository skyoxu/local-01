"""Conservative Chinese action/object hints for the frozen author catalog (ADR-0053)."""

import re

# Localized search expressions, not new definitions. Require co-occurrence inside one
# positive statement. Keep the author reader's negative decisions authoritative.
_HINTS = {
    "definition.g:card-draw-hand-management": (
        r"抽(?:取)?[零一二三四五六七八九十\d]*张?(?:卡?牌|卡)(?!堆|库|区|池)|(?:进入|移入|加入|补充|放入|弃掉|丢弃|抽入|从)手牌",
        r"手牌(?:上限|区|不足|达到|抽取|弃置|全部弃)|弃置.{0,6}手牌",
    ),
    "definition.c:discard_recycle": (r"弃牌堆?.{0,12}(?:洗回|洗入|洗牌|重洗|洗成).{0,10}抽牌堆",),
    "definition.g:deck-composition-roguelike": (
        r"牌组构筑|构筑卡组|(?:新牌|奖励牌|选牌|选卡|卡牌|卡组|选[一1]张).{0,18}(?:加入|添加到|移出|放入).{0,4}(?:牌组|卡组|牌库)",
        r"(?:牌组|卡组|牌库).{0,8}(?:移除|加入|增添|删去).{0,6}(?:张|牌|卡)",
    ),
    "definition.g:depletable-health-pool": (
        r"(?:生命(?:值)?|血量|血条|hp)(?:减少|降低|损失|扣除|扣减|耗尽|归零|降至|下降|变为[0零]|<=?0)",
        r"(?:扣除|失去|损失|减少|消耗|扣减).{0,7}(?:生命值?|血量|hp)",
    ),
    "definition.o:pick_one_upgrade_choice": (
        r"(?:奖励|升级|强化).{0,16}(?:[二三四五六\d]选[1一]|选(?:择|取)?(?:其中)?[一1](?:张|项|个|种))",
        r"(?:[二三四五六\d]选[1一]|选(?:择|取)?[一1](?:张|项|个|种)).{0,8}(?:奖励|升级|强化)",
    ),
}

_NEGATIVE = re.compile(r"取消|禁用|不(?:能|会|允许|加入|再|触发|采用|消耗|启用|提供|支持|使用|进行|抽|需要|可|扣)|没有|并非|未(?:定|决|启用|实现)|待定|暂不|禁止|移除该|[?？]")


def ambiguous(title, matched, text):
    if matched != "格挡":
        return False
    if title.startswith("Parry"):
        return not re.search("招架|弹反|精准格挡|完美格挡|瞬间格挡|格挡窗口", text)
    return title == "Shield" and "盾" not in text


def hints(text):
    # Split hard breaks before stripping inline whitespace and Markdown emphasis.
    for line in text.splitlines():
        for clause in re.split(r"[。；！;]", line):
            clean = re.sub(r"[\s*_]", "", clause.lower())
            if not clean or _NEGATIVE.search(clean):
                continue
            for key, patterns in _HINTS.items():
                for pattern in patterns:
                    if match := re.search(pattern, clean):
                        yield key+"@0.1.0", match.group()
                        break
