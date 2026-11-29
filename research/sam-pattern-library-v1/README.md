# Sam’s Cash Desk｜独立模式库 v1

从扩样版 v2 的四张 CSV 重新建库，不引用旧引擎、旧词表、旧 Lift 或旧脚本，也不把新基线写回旧引擎。请先看 [模式结论](PATTERNS.md) 和 [原创拍摄稿](SCRIPTS.md)。

**决策：缩小到一个可控的长片标题实验。** 假设：在同一条 Sam 工坊长片上，标题明确承诺“用报表读懂这笔生意”，比不提报表的标题更能获得缩略图展示后的点击。这个实验决定是否继续测报表措辞；同行累计公开播放只能用于选题，不能验证该假设。

## 运行

仅需 Python 3.11+ 标准库。以下示例在仓库根目录执行，使用已按仓库说明安装的环境。解压扩样 v2 包，使输入目录包含 `youtube_long.csv`、`youtube_shorts.csv`、`tiktok.csv`、`instagram.csv`；将输入路径换成实际位置。

    python3 -m contf.cli sam-patterns build --input /path/to/samscashdesk-scan-v2 --output ./rebuilt
    python3 -m contf.cli sam-patterns score --library research/sam-pattern-library-v1/patterns.json --track youtube_long --title "Read a Cash Flow Statement With Sam's Furniture Shop"
    python3 -m contf.cli sam-patterns score --library research/sam-pattern-library-v1/patterns.json --track tiktok --concept "She started a furniture business with one paid order." --duration 75
    python3 -m unittest discover -s tests -v
    python3 -m contf.cli sam-patterns replay --input /path/to/samscashdesk-scan-v2 --expected research/sam-pattern-library-v1

`replay` 将四张输入 CSV 重新计算到隔离目录，并与 `baselines.json`、`patterns.json` 逐字节比较；两个 JSON 都带输入 SHA-256。单元测试用显式标注的 SYNTHETIC 数据，不访问网络，也不依赖原始快照。

## 来源与指标

快照名：`samscashdesk-scan-v2`；下表为原扫描访问时间（UTC），不是本次集成重新访问的日期。提交仅含汇总、公开参考元数据和原创研究稿，不含原始采集、私有 Analytics 或任何媒体。原 v2 包的 `REPORT.md`、`fetch-audit.json` 及四张 CSV 保存完整出处：逐行 `url`、`source_url`、`fetched_at_utc`、`published_date`（可得时）、原始展示与精度；JSON 中的 `input_sha256` 用于核对该存档。

| 轨道 | 原始公开来源及参考 | 访问时间 / 参考发布日期 | 观察指标 |
|---|---|---|---|
| YouTube 长视频 | [Videos 列表](https://www.youtube.com/@AccountingStuff/videos?hl=en)；[参考视频](https://www.youtube.com/watch?v=DiVPAjgmnj0) | 2026-11-29 15:41:52 / 未知 | 列表累计公开观看展示 `1.7M`，非精确计数 |
| YouTube Shorts | [Shorts 列表](https://www.youtube.com/@AnaWhiteDIY/shorts?hl=en)；[参考 Short](https://www.youtube.com/shorts/n9pwPIzHpk0) | 2026-11-29 15:42:01 / 未知 | 列表累计公开观看展示 `220K views`，不是 engaged views |
| TikTok | [创作者主页](https://www.tiktok.com/@entrepreneur)、[公开创作者列表端点](https://www.tiktok.com/api/creator/item_list/)；[参考帖子](https://www.tiktok.com/@entrepreneur/video/7706221634708933901) | 2026-11-29 15:42:58 / 2026-11-09 | 列表公开累计播放整数字段 `23100`，不是留存或独立观众数 |
| Instagram Reels | [受检 Reels 列表示例](https://www.instagram.com/techcrunch/reels/) | 2026-11-29 15:42:57 / 不适用 | 未获连续账号序列的逐条播放值；分母不可估算 |

这些是公开平台观测，不是创作者自报或内部审定值。公开视频计数与自有频道分析的区别见 [contF 指标约定](../../docs/measurement.md)及 [YouTube Analytics 官方字段定义](https://developers.google.com/youtube/analytics/metrics)。

## 数据和计算

- **基线：** Videos 与 Shorts 标签页、TikTok 创作者列表、Instagram Reels 各算各的。保留 v2 连续窗口；同轨同账号至少 10 条有播放量且中位数大于零，单条达到中位数的 3 倍即命中。不足的账号或无播放的记录不进分母。Instagram 没有有效账号分母，机器输出为 not_estimable、比率为 null，而非 0%。
- **独立标签：** 先按各轨、各账号定位浏览 v2 英文用词，不看命中标签，查看跨账号反复出现的搭配（如 cash flow statement、collapse of、build a、scrap wood、started with、金额/月）。再写 28 项可解释规则：现金义务、报表、公司逆转、失效链、工件、材料、售价/成本和时长等。规则要求显式词义，不测有无任意数字。YouTube 用标题，TikTok 用去掉标签与提及后的前 180 字符。时长只用 CSV 的秒数；缺字段是未知，不算对照。营业规模、金额和收入字样均不校验商业主张的真实性。
- **标签修订：** 报表识别纳入 `cash-flow statement` 与 `profit & loss`；工件须与制作动作相连，买卖词本身不构成经营者起步的商业语境。TikTok 截断不丢失标点前的完整末词。按原 v2 快照重算后，长片报表仍适合先测；TikTok 起步故事不再达门槛，见[分轨结果](PATTERNS.md)。
- **账号内比较：** 一条规则只比较同时有命中/非命中、且同时有带标签/不带标签内容的账号。设账号 i 有 H_i 条命中，非命中标签占比 p_i。Lift = 匹配账号内实测带标签命中数 ÷ Σ(H_i × p_i)。它是标题标签富集倍数，不是题材的爆款概率。JSON 同时给匹配计数、匹配前的可用计数、账号数、缺失数、来源例子、逐一删除一个匹配账号的 Lift 范围（非置信区间）。
- **过门槛与稳健性：** 匹配后须有至少 10 条带标签命中、10 条带标签非命中、5 个匹配账号，且命中和非命中各出自至少 3 个账号；对照期望必须大于零。未达标标为 untested；数值只为诊断。YouTube 缩写按末位单位上下各浮一档，重算账号中位数上下界，排除可能跨 3× 的行后重新做匹配、门槛和留一计算；这与基线“稳健命中率”的固定分母不同。未做发布年龄控制或样本外检验。

## 如何读评分

`sam-patterns score` 只评请求的一轨。优先用英文待发标题；TikTok 传英文待发文案。同传标题和概念时，概念标签另列，不混入标题评分。只有概念时会标 concept_proxy：把它临时当公开文案，不代表剧本质量。可用 --duration 给计划秒数，纯时长提示不评内容。

只有名义和稳健样本都过门槛、所有留一估计有定义且两套结果和区间均严格落在 1 的同一侧，才入分。每个规则用四个数中最靠近 1 的 Lift（名义值、稳健值及两份最靠近 1 的留一端点）。同一族只计最具体规则（条件多优先，其次匹配账号数、最后按 ID）；同族方向冲突则整族不计。将每个选中 Lift 限制在 0.25–4 后，取 log₂ 的均值：分数 = 50 + 25 × 该均值。没有可用规则输出 null；不是打零分。分数是轨内的诊断指数，不是播放预测、质量分或跨平台排名，相关标签也不代表独立证据。

## 文件

| 文件 | 用途 |
|---|---|
| baselines.json | 四轨原始覆盖、可判定分母、逐账号基线、名义/稳健命中数与比率 |
| patterns.json | 四轨完整标签、名义/稳健比较、阈值、参考视频链接与输入快照指纹 |
| `src/contf/sam_features.py` / `sam_library.py` / `sam_score.py` | 标签、重建与评分 |
| `src/contf/sam_replay.py` / `tests/test_sam_library.py` | 离线逐字节重放与单元测试 |
| PATTERNS.md / SCRIPTS.md | 中文结论与英文原创拍摄稿 |

两个 JSON 合约均不属于自有流量的 observation 合约。`baselines.json`（`schema_version: 1`）以轨道为键，含轨道、同类分组及创作者计数，无法估算的比率为 `null`；`patterns.json`（`schema_version: 2`）以轨道、模式 ID 为键，含计数、名义和稳健比较、逐一去账号区间及公开参考案例，附全局支持门槛；低于门槛的点估计不会进入评分。评分要求 `tag_fingerprint` 与当前标签定义一致；缺失或不匹配时须用当前代码重建。指纹涵盖规则表、轨道、TikTok 字符上限及文本预处理版本；修改文本预处理时须更新 `TEXT_LEAD_VERSION`。

**下一步：** 由内容负责人先审核[长片稿](SCRIPTS.md)和示例账本，获批后固定 Sam 频道、成片、时长及缩略图，只比较两个英文标题。预先记录假设、版本、参考链接、主题/钩子/冲突/回报；模型与成本如未产生或未知则不假造。按实际发布年龄记录 24/72/168 小时观察和流量来源；有条件时报告同口径展示、CTR 与观看时长，无可比数据则保留 insufficient-data；没有随机分配就不作因果解读。Shorts 和 TikTok 的候选另行验证。
