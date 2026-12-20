"""ADR-0053. Synthetic regression, authored outside the provider; not a corpus gold set."""

# Check a targeted concept, not whether some unrelated result occurred.
CHECKS = [
    ("run", "motion.body", "Run the ledger check when a run ends.", "切到结算界面时，执行一次连通性检查。",
     "Hold Shift to run faster across the field.", "按住加速键，角色在地面上持续奔跑，移速提高。"),
    ("damage_over_time", "combat.status", "Draw a dot at the center of each icon.", "地图格子正中央绘制一个红点。",
     "Poison inflicts damage over time, removing health every second.", "中毒后每秒扣除生命值，持续五秒。"),
    ("hiding", "actor.hide", "Hiding the browser tab should mute the track.", "隐藏窗口时暂停倒计时。",
     "Hiding in the locker keeps the guard from detecting the player.", "玩家躲进衣柜，守卫无法发现他。"),
    ("companion-possession-control", "actor.possess", "Ball possession changes at the whistle.", "裁判吹哨后交换球权。",
     "Possess an enemy to control it and use its abilities.", "玩家附身敌人并操控它，借用它的技能。"),
    ("dialogue-choice-consequences", "story.branch", "Keep the control inside the panel.", "把确认按钮放到面板内部。",
     "A dialogue choice changes the ending of the story.", "玩家在对话中作出选择，改变剧情走向与结局。"),
    ("friendly_fire", "combat.friendly", "Reduce ally damage taken with a ward.", "为友方分担受到的伤害。",
     "Friendly fire allows a player's shots to injure teammates.", "开启友军伤害，子弹会误伤队友。"),
]

EXTRA = [
    "work:Inside", "作品：Inside", "Inside", "The lantern is inside the dome.",
    "《Slay the Spire》 Deck building", "Slay the Spire: Deck building",
    "幽蓝风铃每逢玻璃蝴蝶落下便把昨日折成纸鹤。",
    "The glass orchid folds echoes into crimson promises.",
]
