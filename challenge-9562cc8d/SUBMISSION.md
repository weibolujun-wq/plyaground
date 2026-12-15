# 科研图件复核工具 1.0.0

## 好任务

同一张图里，点可能对应一次观测，也可能表示一组均值。重复导出改变样本量，误差线口径混用改变读者判断。本工具从原始科研表建立可追踪的图元，再复算原始数值与区间，并检查实际导出。

## 好作品

完整目录作为 Skill 安装。核心依赖 Python 3.10+、NumPy 1.24+、Pillow 10+ 和覆盖实际字符的字体。可选 t95 区间需要 SciPy。优先用预装环境；允许联网时可执行 python -m pip install numpy pillow scipy。本地测试使用 Python 3.12、NumPy 2.3.5、Pillow 13.0.0。字体不随工具分发。中文可配置实际可用且许可允许的思源黑体等字体，核对特殊字符及许可。

### 最小调用示例

在本目录运行，输出目录需尚不存在。demo.csv 为人工示例，id 为文本观测标识，arm 为组别，day 为天数，reading 是以毫米记录的响应值，NA 表示缺测。demo.json 是计划模板。

```sh
python3 -B test_viz.py -v
python3 -B render.py demo.json demo-run
python3 -B verify.py demo.json demo-run
```

示意输出仅描述示例。12 行中消解重复 1 行，排除缺失 1 行，显示 10 点。Control 和 Treatment 各 5 点，均值为 2 与 5 mm，线段为均值上下各一个样本 SD（约 1.581 和 2.000 mm）。没有显著性检验，不能推断干预有效。另可将 kind 设为 scatter、fields 设为 ["day","reading"]；或设为 heatmap 并移除 group、给定简短轴标签。

### 计划字段

| 参数 | 约定 |
|---|---|
| case_id、source、file、title | 实际案例 ID、来源定位、相对计划文件的路径、单行标题。 |
| table、encoding、delimiter | 指定 table 时只读 SQLite；否则读取唯一表头 CSV，默认 utf-8-sig 与逗号。 |
| mirror、mirror_table、mapping | 可选对照 SQLite 路径、表名、主源列到数据库列的一一对应表。比较规范化行的多重集合，需覆盖用于分析的字段。 |
| kind、fields、units、labels | scatter 按 x,y 顺序，interval 一个 y，heatmap 至少两列。单位表覆盖数值列，无量纲注明 1。labels 为列名到图示短名映射。 |
| keys、group、order | 身份键数组、组别列、完整组序字符串数组。相同键且原行一致时消解重复；无键保留相同行。最多 6 组，超出需分面。 |
| missing、aliases、bounds | 按列指定缺失字符串列表、文本映射表、原单位闭区间 [下限,上限]。null 表示无界。先去首尾空白再判缺失与映射。 |
| error、independence、seed | SD、SE、t95、none。样本方差分母 n−1，SE=SD/√n。t95 需独立性及分布依据，调用 n−1 自由度 t 分位数。抖动种子默认 1729。 |
| xscale、yscale | linear 或 log（底 10）。分类轴不能取对数，非正数值或区间停止。 |
| width_mm、height_mm、dpi、font_pt、font | 默认 170×116 mm、320 dpi、9 pt。宽 75–360、高 60–360 mm，300–1200 dpi，最多 4800 万像素，字号 8–18 pt。font 为字体文件路径。 |

source.py 负责原始行审核，marks.py 构造图元，style.py 定义配色形状。热图使用全部目标字段完整且至少三行的 Pearson r，常量列为 NA，色标以零为中心。render.py 输出可编辑 SVG、印刷 PNG、灰度图和预览。SVG 文字未嵌入字体，PNG 为独立高分辨率成图。caption.txt 是英文草稿，按任务语言调整。audit.json 和 evidence.json 记录原始值、去向、分母、图元、版本、输入和字体摘要。复跑要保留计划、实际代码、输入定位与相同字体。delivery.py 是复用的交付结构检查器。

空表、歧义、冲突、标签越界或缺字时检查报错，修正后用新目录重跑。自动碰撞检查仅覆盖栅格文字，不保证跨字体渲染和所有遮挡都能识别。大表、复杂排版、配对、聚类、原始单位转换和额外图型需按 SKILL.md 编写适配代码。升级依赖或更换字典时增加反例并重新检查实图。

## 好效果

示例只排除缺失会保留 11 行，Treatment 均值为 5.5 mm；按 ID 消解重复后为 5 mm。十轮反例覆盖配置、身份冲突、数据库重复次数、误差口径、未定义相关、灰度区分、对数域、印刷规格、缺字和标签、成图篡改。11 项本地测试通过。修改 SVG 元素并重建哈希后，重放仍能发现差异。另以 1030、150、178 行合成数据检查三种图形。本地未执行正式案例、平台基础 Agent 对照或可选 SciPy 区间，不推算官方得分。
