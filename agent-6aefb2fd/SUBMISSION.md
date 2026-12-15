# 科研多步骤分析 1.0.0

## 好任务

科研表格从导入到报告经常发生分母漂移。例如统计分析排除了缺失和重复，作图却重新读取了原表，甚至两组名单互换时仍能保持相同总人数。本工具围绕一个具体任务展开：让每一个汇报数字、组别和点都能回到同一批观察，并使失败的步骤可恢复。

## 好作品

加载本目录的 SKILL.md。核心 Python 3.10+、NumPy 1.24+、Pillow 10+，sqlite3 为标准库。允许联网时可用 python -m pip install numpy pillow scipy；SciPy 仅供可选分布诊断、尾概率复核和 t95 误差线。需要覆盖目标文字的字体，不捆绑字体。优先使用预装依赖。实际测试为 Python 3.12、NumPy 2.3.5、Pillow 13.0.0，未测试可选 SciPy 路径。

### 最小示例

在本目录执行。demo.csv 为人工接口示例，id 是文本观测编号，arm 是独立组别，y 是毫米读数，NA 是缺失标记。demo.json 指定 B 减 A，假定各 ID 独立，采用双侧 Welch 检验。

```sh
python3 -B -m unittest test_flow test_skill
python3 -B pipeline.py demo.json demo-run
python3 -B pipeline.py verify demo.json demo-run
```

示例输出：10 行中 1 条重复、1 条缺失，8 条纳入，每组 4 条。B、A 均值分别为 4.5、2.5 mm，差为 2.0 mm，95% CI 约 [−0.234,4.234] mm，t(6)=2.191，p≈0.071。图上误差线为各组样本 SD，不能解读为差值置信区间。区间跨零，证据不足以断定有差异或等效。上述仅为接口演示。

### 计划字典

所有路径相对计划文件，列名必须与表头一致。JSON 不允许重复键。

| 参数 | 约定 |
|---|---|
| case_id、source、title | 实际案例 ID、字典或原表出处、可选图题。 |
| csv、encoding、delimiter | 唯一表头 CSV，默认 utf-8-sig 和逗号。规范表以 UTF-8 逗号重写，保留逻辑行序。 |
| db、table、map | 省略 csv 时从指定 SQLite 表取数。双源时 map 从 CSV 列一一映射至数据库列，至少包括分析和身份列。对比多重集合，不丢重复次数。 |
| design、design_basis | describe、groups、paired 或 linear。推断必须写设计依据。 |
| response、units、predictors | 结局、数值列到单位的映射、数值解释变量列表。无量纲用 1。groups 和 paired 不接受额外解释变量。 |
| keys、group、order | 身份列数组、分组列、完整组序（字符串数组）。配对键须含个体与组列。无键保留相同行。无分组时省略 group 和 order。 |
| missing、aliases、bounds | 字段到缺失字符串数组、文本别名映射、闭区间 [下限,上限]。空边界用 null。去首尾空白后先判缺失，接着映射。异常范围须有字典依据。 |
| alpha、equal_variance | 默认 0.05、false。只有共同方差依据充分时改 true。检验双侧。 |
| bootstrap、permutation、exchangeability、seed | 可选，组间或配对计划可设 bootstrap 为 5000。两组置换需写可交换性依据，permutation 为 1000 以上整数。统计随机种子默认 271828。 |
| plot | 可覆盖 labels 字典、width_mm、height_mm、dpi、font_pt、font、error、independence、xscale、yscale 和抖动 seed。不得修改纳入名单。 |

### 输出、方法与恢复

pipeline.py 的 run.json 保留环境、代码哈希、阶段耗时、复用情况、失败原因和产物路径。五段逻辑工作分成四个保存点，清洗和统计共用一个保存点，确保样本同步。目录签名跟随输入、参数、代码和环境；包含 SQLite WAL 指纹。已损坏的阶段被隔离，改标题只重做图与报告。阶段通过临时目录提交。运行目录必须可写且每次仅一个写入者；大表需分批适配。不要直接编辑缓存。verify 用相同源和计划在新目录重算，比对正文、图、来源及数值，忽略临时路径造成的内部计划摘要差异。不能防止恶意改写程序本身。

- source.csv、schema.json、audit.json、eligible.csv、lineage.csv 和可选 pairs.csv 分别说明数据、字段、去向、纳入名单、点到源行映射及配对差值。缺失按每个计划的完整样本处理；真零保留。异常标记 1.5 IQR，默认不删除。相同身份只有原行完全相同时才合并。同键冲突、无可用样本、数据库不匹配、未确认单位等会阻断正式结论。失败时查看 partial_dir 或最近的成功阶段。
- analysis.json 存全精度描述、检查和推断。样本 SD 分母 n−1，分位数线性插值。默认 Welch，报告成对 Holm 校正及边际区间，另有 Bonferroni 同时区间；Hedges g 用合并 SD 和 gamma 修正，η² 是描述性组间平方和占比。配对检验对齐 ID 后对差值作 t 检验。回归含截距、普通与 HC3 近似区间、VIF 和影响点。可选 bootstrap 按组内或配对差重采样，区间为边际百分位近似。置换检验只作敏感性分析。audit_check.py 重读原值，另算分母与关键估计；分布函数共享，外部方法仍需交叉复核。
- figure.png、figure.svg、gray.png、caption.txt、evidence.json 由同一份纳入表生成。组间图与配对图显示原始值和均值，误差可选 SD、SE、t95、none。t95 需给出 independence。无分组多变量描述用完整样本 Pearson 热图，常量显示 NA。回归只画第一预测量与响应的未调整散点。默认 170×116 mm、320 dpi、9 pt，最多六组。SVG 保留文字，未嵌入字体。缺字或裁剪时明确选择 font、增大尺寸或分面。请打开成图。
- report.md 和 summary.json 是可复核草稿。code/、replay.json 和 source.csv 可在产物目录按 REPLAY.md 重放规范表。双源对账或原始查询仍需原始数据与 recipe.json。正式 result.json 必须按当次契约生成。复杂抽样、混合模型、时间序列、特殊版式和跨任务校正依照 SKILL.md 扩展。提交包复用本仓库统计和绘图模块，运行不需要下载另两项作品。

## 好效果

示例只删除缺失会保留 9 行，使均值差变成 1.7 mm。按身份核对后为 2.0 mm。十轮反例覆盖配置污染、WAL 更新、缓存损坏、标题变化、组员互换、配对丢失、失败证据、回归投影、异地重放和篡改复算。共 36 项本地测试通过。另以 1030、150、178 行固定种子合成数据和 SQLite 镜像执行不同分析路径并无缓存复核。没有运行平台正式案例或官方对照，不声称官方得分、耗时提升或隐含结论。维护时保留旧计划和脚本版本，在新目录复查测试及交付。
