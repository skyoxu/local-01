// AD-8/10, ADR-0031/32. Static examples never join the project's evidence graph.
import {ArrowRight,Network,Route,ScanSearch} from 'lucide-react'
import './graphGuide.css'

export function GraphGuide(){
  return <div role="region" aria-label="依赖关系图使用说明和实例" tabIndex={0} className="mg-guide">
    <div className="mg-read">
      <h3>顺着箭头看影响，逆着箭头找原因</h3>
      <p>箭头从上游指向依赖它的下游。下面用一款卡牌游戏举例，图中的规则只用于演示。</p>
      <div className="mg-example">
        <div><span>上游 · 定义参数</span>每回合恢复 3 点能量</div>
        <span className="mg-wire" data-line="parameter">参数依赖<ArrowRight aria-hidden="true"/></span>
        <div><span>当前明细 · 使用参数</span>计算可用能量</div>
        <span className="mg-wire">明确依赖<ArrowRight aria-hidden="true"/></span>
        <div><span>下游 · 使用结果</span>判断能否出牌</div>
      </div>
      <p>把 3 点改成 5 点，先检查能量计算，再检查原先打不出的牌。箭头表示规则之间的依赖，实际影响还要结合原文判断。</p>
      <div className="mg-cases">
        <div>
          <strong><ScanSearch/>聚焦视图</strong>
          <h4>改了能量，哪些规则要看？</h4>
          <p>搜索「能量」或输入明细编号（如 #12），选中恢复能量的规则。设为<b>上游 0 层、下游全部</b>，沿箭头逐条检查。</p>
          <p>反过来，想查为什么不能出牌，就选出牌条件，设为<b>上游全部、下游 0 层</b>。只看直接关系时选 1 层。</p>
        </div>
        <div>
          <strong><Network/>全局视图</strong>
          <h4>能量和卡牌在哪里关联？</h4>
          <p>保持「按机制分组」，找到能量和卡牌两个机制。<b>点击它们之间的连线</b>，逐条展开两端的依据，核对引用行号。</p>
          <p>双击机制查看内部明细，点击「返回全部机制」回到全图。取消分组可同时查看各条明细。</p>
        </div>
        <div>
          <strong><Route/>路径追踪</strong>
          <h4>恢复能量怎样影响出牌？</h4>
          <p>起点选「每回合恢复 3 点能量」，终点选「判断能否出牌」。看中间经过哪些规则。没有路径时，用 <b>⇄ 交换起点和终点</b>检查方向。</p>
          <p>默认跳过绕回同一明细的分支。有循环时，勾选「包含反馈循环」可查看例如出牌后回能、再影响出牌的关系。</p>
        </div>
      </div>
      <h4>怎样读懂连线和卡片？</h4>
      <div className="mg-legend">
        <p><i/>实线 · 明确记录的依赖</p>
        <p><i data-line="parameter"/>青色点线 · 共享参数产生的依赖</p>
        <p><i data-line="cycle"/>橙色虚线 · 循环依赖，可能属于正常玩法</p>
      </div>
      <p>一条线可能汇总多种关系，点击连线可查看每一对明细。单击卡片可看原文和直接上下游。明细卡上的 <b>↑ 2 ↓ 5</b> 表示它依赖 2 条明细，另有 5 条明细依赖它。</p>
      <div className="mg-key">
        <span>原文</span><span>推断</span><span>未决</span><span>待复核</span><span>已弃用、已撤回或历史记录</span>
      </div>
      <h4>找不到明细或看不清全图？</h4>
      <p>「源头明细」只列出没有上游且有下游的规则。其他明细可按名称、编号、ID 或原文搜索。找不到路径仅说明本版已提取的资料中没有对应的有向路径。</p>
      <p>拖动空白处平移，滚轮缩放。迷失位置时点「适应画布」或「定位当前节点」。双击明细可重新聚焦，用后退和前进切换浏览记录。</p>
      <p className="mg-note">查看关系图只使用本版已保存的数据，不修改 GDD，也不消耗模型额度。</p>
    </div>
  </div>
}
