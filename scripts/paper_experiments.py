"""Produce the paper tables and learning curves from a clean checkout, offline by default."""
import argparse
import csv
from html import escape
import math
from pathlib import Path
import tempfile

from experiment_evaluation import DOMAINS, MODELS, ROOT, collect, read, replay_release

BENCH = ['ALFWorld', 'DBBench', 'WebShop', 'OS Interaction']
CSS = """
*{box-sizing:border-box}body{margin:0;background:white;color:#183039;font:16px/1.6 system-ui,-apple-system,sans-serif}
main{max-width:1180px;margin:auto;padding:36px clamp(14px,4vw,52px) 72px}h1{font-size:clamp(26px,4vw,38px);margin:0}h2{font-size:24px;margin:0}p{margin:5px 0 12px}section{margin:34px 0}a,summary{color:#08685f}nav{display:flex;gap:8px 20px;flex-wrap:wrap}
.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-size:14px;margin:10px 0 14px;font-variant-numeric:tabular-nums}th,td{text-align:left;vertical-align:top;padding:7px 10px;border-bottom:1px solid #dae5e3}th{white-space:nowrap;background:#eef4f2}.num td:not(:first-child),.num th:not(:first-child){text-align:right;white-space:nowrap}td:first-child{font-weight:600}small,.note{color:#506568;font-size:14px}code{overflow-wrap:anywhere}summary{cursor:pointer}details{margin:9px 0}.plots{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 18px}figure{margin:0}svg{display:block;width:100%;height:auto}figcaption{font-weight:600}svg text{font:11px system-ui;fill:#52666b}.legend{font-weight:600}footer{border-top:1px solid #d6e1df;padding-top:12px}@media(max-width:680px){.plots{grid-template-columns:1fr}th,td{padding:5px 7px}}
"""
def table(headers, rows, numeric=False):
    head=''.join(f'<th>{escape(str(h))}</th>' for h in headers)
    body=''.join('<tr>'+''.join(f'<td>{escape(str(v))}</td>' for v in row)+'</tr>' for row in rows)
    return f'<div class="scroll"><table class="{("num" if numeric else "")}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def chart(title, budget, series):
    x=lambda r: 38 + 380*r/budget
    y=lambda v: 122-v
    marks=[]
    for value in [0,50,100]:
        marks.append(f'<path d="M38 {y(value)}h380" stroke="#dce6e3"/><text x="31" y="{y(value)+4}" text-anchor="end">{value}</text>')
    for points,color,connect in series:
        if connect:
            coords=' '.join(f'{x(r):.1f},{y(v):.1f}' for r,v in points)
            marks.append(f'<polyline fill="none" stroke="{color}" stroke-width="1.6" points="{coords}"/>')
        for r,v in points:
            marks.append(f'<circle cx="{x(r):.1f}" cy="{y(v):.1f}" r="2.2" fill="{color}"><title>轮 {r} · {v:.2f}%</title></circle>')
    return (f'<figure><figcaption>{escape(title)}</figcaption><svg viewBox="0 0 446 146" role="img" aria-label="{escape(title)}">'
            +''.join(marks)+f'<text x="38" y="141">0</text><text x="418" y="141" text-anchor="end">{budget} 轮</text></svg></figure>')


def frontier(path):
    if path is None:
        return '<p class="note">等待有完整用量回执的同预算实验。缺失 token、价格或终测成绩的条件暂不画点。</p>'
    with path.open() as f:
        rows=list(csv.DictReader(f))
    result=[]
    for row in rows:
        for k in ['usd','tokens','success_pct']:
            row[k]=float(row[k])
            if not math.isfinite(row[k]) or row[k]<0 or (k=='success_pct' and row[k]>100):
                raise ValueError(f'Invalid {k}')
        if not all(row[k].strip() for k in ['method','solver','domain','protocol','budget_group']):
            raise ValueError('Missing Pareto comparison group')
    for row in rows:
        group=['solver','domain','protocol','budget_group']
        peers=[p for p in rows if all(p[k]==row[k] for k in group)]
        def on_front(cost):
            return not any(p[cost]<=row[cost] and p['success_pct']>=row['success_pct'] and
                           (p[cost]<row[cost] or p['success_pct']>row['success_pct']) for p in peers)
        result.append([row['method'],*(row[k] for k in group),f"{row['usd']:.4f}",f"{row['tokens']:g}",
                       f"{row['success_pct']:.2f}",'是' if on_front('usd') else '否','是' if on_front('tokens') else '否'])
    return table(['方法','Solver','环境','协议','预算组','$','tokens','成功率 %','$ 前沿','token 前沿'],result)


def render(studies, costs=None, live_url=None, replay=None):
    data=read(ROOT/'configs/paper/reported.json')
    titles=['主榜 · 三款 Solver','Loop · 四个组件','4B 架构 · 3 × 3','选版与过拟合','预算、费用与效果']
    links=''.join(f'<a href="#exp{i}">{t}</a>' for i,t in enumerate(titles,1))
    parts=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>HookEvo · 五组实验</title><style>'+CSS+'</style><main><h1>HookEvo 的五组实验</h1><p>主榜固定 GPT-6.1 Sol（high）和 Scope C。论文原报、验证选版终测、搜索成本各用自己的记录。</p><nav>'+links+'</nav>']
    def section(i):
        parts.append(f'<section id="exp{i}"><h2>{titles[i-1]}</h2>')
    section(1)
    parts.append('<p>每一行都是 Ours；四域分别进化独立程序。第一行为原论文所报的 4B 检查点，三款 Solver 的新协议均以验证选版后冻结的程序参评。</p>')
    pub=data['headline']
    main=[['Qwen3-4B · 论文原报',*[f'{pub[d][1]:.2f} ± {pub[d][2]:.2f}' for d in DOMAINS],'63.95']]
    if replay:
        main.append(['Qwen3-4B · 发布程序新复测',*[f'{replay[d]:.2f}' if isinstance(replay.get(d),float) else replay.get(d,'待复测') for d in DOMAINS],'—'])
    for model in MODELS:
        cells=[studies.get((model,d),{}) for d in DOMAINS]
        values=[c.get('percent') for c in cells]
        main.append([model+' · 验证选版',*[f'{v:.2f}' if v is not None else c.get('phase','待终测') for c,v in zip(cells,values)],
                     f'{sum(values)/4:.2f}' if None not in values else '—'])
    parts.append(table(['Ours / Solver',*BENCH,'均值 %'],main,True))
    parts.append('<details><summary>4B 原榜参照与复现口径</summary>'+table(['4B 方法',*BENCH],[['Bare · 文献','16.51','44.00','29.50','21.50'],['Life · 文献','88.07','65.00','45.50','39.60'],['Life · 同执行器复测','87.77','64.11','41.33','36.81']],True)+'<p>原榜四列分别有 109、300、200、144 道留出题；旧 4B 主结果是已测最高检查点三次执行的均值 ± 样本标准差。新的 Ours 必须由本模型的 Sol-C 搜索选出；跨模型部署另列迁移实验。</p></details>')
    if live_url:
        parts.append(f'<a href="{escape(live_url)}">8B 实时填表进度与 14 种外部方法</a>')
    parts.append('</section>')
    section(2)
    parts.append('<p>Full 是四步都保留。控制 Solver、Improver、R0、数据、预算和选版规则，从头搜索，每个对照只改一个因素。正式同协议消融成绩待补。</p>'+table(['组件','Full 做什么','怎么消融','验收依据'],[
        ['观察','读本批逐题轨迹，定位错误步骤。','保留分数，关闭逐题读取及间接检索。','终测差值；附中段失败的实际读取记录。'],
        ['提案与安装','把文字或程序改动装入允许的位置。','同权限下单位置提交 vs 多位置联改；另做单位置连续两改后统一验收。','报告提案数、验收数和联动收益。'],
        ['配对评估与晋升','父子同题同种子；涨分且有可观测行为变化才晋升。','单独去行为门槛、去分数门槛。','晋升率、仅因行为未变被拒数 / 有效配对数。'],
        ['反馈与继承','下一轮继承保留版，并可读历史。','去上轮决策；再分别关闭祖先、被拒子代、同题历史成功案例。','比较重复失败与逐题修对/改错。']])+'</section>')
    section(3)
    parts.append('<p>A 改提示词；B 每次替换一个独立组件；C 可以联合改多个处理函数、文字与共享状态。下表逐行使用原稿的范围对照表，四榜等权。</p>')
    parts.append(table(['Improver','范围',*BENCH,'均值 %'],[[*r[:2],*[f'{v:.2f}' for v in r[2:]]] for r in data['scope_table']],True))
    parts.append('<p class="note">原稿注明 ALFWorld Sol-C 的范围对照为 20 轮，主榜历史为 40 轮；WebShop 主榜为两段共 80 轮。DBBench 与 OS 的 Luna-C、Terra-C 各仅一次执行。</p><details><summary>下一版架构要验证什么？</summary><p>例如 ALFWorld 中，一个位置记录库存，另一个位置在选动作时读取库存。先在同父版上构造仅写、仅读、联合、均不改四格；再让单改和联改两组拥有同一套读写接口、相同预算，比较逐次提交和联合提交。新增接口对两组同时开放。若保留“Sol 更擅长联合修改”的主张，再用 Terra 或 Luna 重复，比较两位 Improver 各自的 C−B，报告收益与退步。</p></details></section>')
    section(4)
    parts.append('<p>读三个不同的量：已测检查点中的最高测试值、搜索最后保留程序的测试值、独立验证集选中程序的冻结终测值。前两项的落差衡量对选点的敏感性；训练继续提高、验证却回落，才进一步支持过拟合解释。</p>')
    plots=[]
    gaps=[]
    for d,name in zip(DOMAINS,BENCH):
        rec=data['osbench_curve'] if d=='osbench' else read(ROOT/'artifacts'/d/'evaluation.json')
        train=[(r['round'],r['train']) for r in rec['rows'] if r.get('train') is not None]
        val=[(r['round'],r['validation']) for r in rec['rows'] if r.get('validation') is not None]
        test=[(r['round'],r['score']) for r in rec['tests']]
        peak=max(v for _,v in test)
        retained,score=data['retained'][d]
        fresh=studies.get((MODELS[0],d),{}).get('percent')
        gaps.append([name,f'{peak:.2f}',f'{pub[d][1]:.2f}',f'{retained} · {score:.2f}',f'{peak-score:+.2f}',f'{pub[d][1]-score:+.2f}',f'{fresh:.2f}' if fresh is not None else '待独立终测'])
        series=[(train,'#18765c',True),(val,'#a26812',False)]
        if d=='webshop':
            plots.append(chart(name+' · 两阶段训练',rec['budget'],series))
            plots.append(chart('WebShop · 测试归档内轮号',40,[(test,'#375ab1',False)]))
        else:
            plots.append(chart(name,rec['budget'],series+[(test,'#375ab1',False)]))
    parts.append(table(['环境','曲线实测最高','论文主榜','训练末版','曲线最高−末版','主榜−末版','新协议验证选版后终测'],gaps,True))
    parts.append('<p class="note">差值单位为百分点。WebShop 曲线最高 47.00%，论文 48.17% 来自单独冻结复测；下图分开展示两阶段训练与测试归档内轮号。旧运行的末版来自训练保留规则。跨运行的新版终测不参与旧曲线内部差值。</p><p class="legend"><span style="color:#18765c">绿色：候选训练成功率</span>　<span style="color:#a26812">棕色：验证观测</span>　<span style="color:#375ab1">蓝色：测试观测</span></p><div class="plots">'+''.join(plots)+'</div><p class="note">每个点均为归档观测；缺验证记录的轮次留空。训练批次可轮换，WebShop 训练曲线展示严格成功率，晋升目标为平均奖励。新搜索用验证选择，测试仅在封存后调用；如需逐检查点测试诊断，应先锁定选版，再离线回放。</p></section>')
    selected_rows = [[model, BENCH[DOMAINS.index(domain)], r['selected'],r['validation_metric'],
                      '；'.join(f'{v} {score:.2f}' for v,score in r['validation']),
                      r['phase'] if r['percent'] is None else f"{r['percent']:.2f}%"]
                     for (model,domain),r in studies.items() if 'selected' in r]
    if selected_rows:
        parts.append('<details><summary>验证选版记录与独立冻结终测</summary>'+table(
            ['Solver','环境','胜出版本','验证指标','候选与验证分（×100）','终测'],selected_rows)+'</details>')
    section(5)
    parts.append('<p>每个点是一种方法在同一 Solver、环境、题单、评分与预算协议下的搜索结果。横向分别看总美元和总 token，纵向用验证选中程序的冻结终测成功率。相同或更低成本且成绩更好，或相同成绩但成本更低，即支配另一点。</p>')
    parts.append(table(['先对齐的预算','需要记录'],[['搜索机会','相同起始程序、训练顺序、种子、提案数和父子评估题次上限；连续两次单改按两次提案计。'],['训练与选版','记录实际训练、验证、重试题次；分别列 Improver / Solver 的输入和输出 token、价格版本、墙钟与等待。'],['报告成本','预先锁定是否含验证与重试；冻结部署费用单列。作者冻结产物的复测只算部署，重新搜索单列。'],['独立重复','先列各次搜索的结果和离散程度。batch 10/20/40 固定样本曝光，另列更新次数。']]))
    parts.append(frontier(costs)+'</section>')
    parts.append('<details><summary>审稿补实验与论文落点</summary>'+table(['意见','交付'],[
       ['W1 检查点选版','实验 4：记录每次测试调用和封存点，按验证选版出主表。'],
       ['W2 不同预算','实验 3、5：匹配可见信息、任务、提案数和评估预算；独立种子重复，报告区间与成本。'],
       ['W3 共享状态与编辑范围','实验 2、3：同权限单改/联改，正交切换共享状态；冻结同父补丁做写/读 2×2。'],
       ['W4 商品类型过拟合','附录：报告 WebShop 各类训练/测试覆盖、gate 改写动作比例及逐题修对和改错。'],
       ['W5 可审计性','附录：生成代码权限、评分隔离、行为门槛拒绝率、真实中段轨迹与复跑入口。'],
       ['机房超时','按题区分模型步数用尽与排队超时。保留原记录并按预先约定在同种子配对补测，记录额外调用和费用。']])+'</details>')
    parts.append('<footer><p>在仓库根目录运行 <code>python3 scripts/paper_experiments.py</code> 生成本页。在配置好模型和环境的实验机运行 <code>python3 scripts/paper_experiments.py --replay-release runs/retest</code>，会逐域重测公开的 4B 程序并填入独立成绩行。附加已封存的真实搜索用 <code>--study studies.json</code>；完成已有封存程序的测试加 <code>--evaluate</code>；导入预算表加 <code>--costs costs.csv</code>。</p><a href="https://arxiv.org/abs/2611.27294">论文原文</a> · <a href="https://github.com/HuangShengZeBlueSky/HookEvo">HookEvo 源码</a></footer></main></html>')
    return ''.join(parts)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=Path('runs/paper-experiments.html'))
    parser.add_argument('--study',type=Path,help='JSON index of native Sol-C workspaces')
    parser.add_argument('--evaluate',action='store_true',help='finish tests for eligible sealed workspaces')
    parser.add_argument('--costs',type=Path,help='CSV of matched-budget measurements')
    parser.add_argument('--replay-release',type=Path,metavar='OUTDIR',help='run independent evaluations of the released 4B checkpoints')
    parser.add_argument('--domains',nargs='+',choices=DOMAINS,default=list(DOMAINS),help='domains for release replay')
    args=parser.parse_args()
    if args.evaluate and not args.study:
        parser.error('--evaluate needs --study')
    replay=replay_release(args.replay_release,args.domains) if args.replay_release else None
    result=render(collect(args.study,args.evaluate),args.costs,replay=replay)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=args.output.parent,delete=False) as f:
        f.write(result)
    Path(f.name).replace(args.output)
    print(args.output.resolve())


if __name__=='__main__':
    main()
