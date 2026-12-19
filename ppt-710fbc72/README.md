# 学术演示稿模板迁移与全册复核

版本 3.1.0。输入为可读的研究材料、目标 PPTX/POTX，可选原始 PPTX。Agent 阅读并形成 page plan，脚本负责确定性排版、导出核查和版本交付。原始页不被改写。入口见 SKILL.md。

## 安装与最小复现

优先用已有环境。Linux 另需系统字体与 LibreOffice Impress（soffice），可选 poppler-utils 提供 pdftotext、pdffonts、pdftoppm。Python 3.10+，以下是 PyPI 包，受限环境先探测可用组件。核心装配依赖 lxml、Pillow。原生图表和示例需要 python-pptx、XlsxWriter，PDF 读写可用 pypdf 加 pypdfium2，或 PyMuPDF、Poppler 替代。reportlab 用于 PDF 单测，jsonschema 用于复杂合同。

```sh
python3 -m pip install "lxml>=4.9" "Pillow>=10.1" "pypdf>=4" "pypdfium2>=4" "python-pptx>=1.0" "XlsxWriter>=3" "reportlab>=4" "jsonschema>=4.18"
python3 -B demo.py demo
python3 -B compare.py demo
python3 -B -m unittest -v test_adapt
python3 -B adapt.py inspect demo/target.pptx
python3 -B review.py demo/wide
python3 -B finish.py demo/case.json demo/out --plan demo/wide.resolved.json --run demo/wide
python3 -B finish.py demo/case.json demo/out
```

从本目录执行，demo 须为新目录。前两条示例命令不需要 Office。示例使用 python-pptx 自带模板生成两种页面比例和一份四页原稿。example.txt 和 example.json 是虚构教学材料，以普通套筒和带翅片套筒的冷却时间为例。输出示意为 4 页、150 秒，结果页展示中位数 12 min 和 9 min，最后一页限定到单一风速。wide、chart、image 分别用原生表格、可编辑图表及等比图片。不会产生任何正式案例答案。

## 工单字段

相对文件名均从计划文件父目录解析。UTF-8 JSON 不允许重复键。正式情形使用新的计划和证据。

|层级|字段与含义|
|---|---|
|全局|case_id 保持原类型，base 指向目标模板，audience、seconds、max_slides 必填，exact_slides 为精确数量，min_pt 为文字下限。模板含示例页时须确认后设置 replace_samples 为 true。|
|迁移|starting_deck 指向另一个原始演示稿。from_pages 按 1 起算，rationale 说明变更，新增页给空数组和 added 为 true，omitted 用原页数字字符串映射理由。无初稿时去掉这些字段。|
|约束|rules.layouts 为允许的 slideLayout 文件名数组，master 为完整包内路径，title_pt 与 body_pt 为降序字号数组，preserve_order 为一对一保序，reserved_pt 为禁止框数组，每项按左上角 x、y、宽、高的点数。标题默认 30、28、26、24，正文默认 20、18、16。|
|页|role 可取 question、method、result、limitation 等，claim 与 blocks["0"] 一致，cue、bridge、seconds 必填，limit 写边界。cover 标识封面。layout 可锁定到具体文件名。bind 从语义键映射到目标 idx，sizes 从语义键映射到指定磅数。|
|复用|reuse 可写 {"1":[2,"1"]}，从原稿第 2 页的占位符 1 读取文字到语义块 1。非占位符文字用 "#形状ID"。不要同时在 blocks 里填同一个键。复用的是文字，仍须引用支持它的材料。|
|证据|evidence 是对象数组，source 为真实 PDF、PPTX 或 UTF-8 文本，page 为实际页序，quote 给连续原句，locator 给章节、图号或表行，kind 取 result、method、context、question、limitation、schematic、prior。结果页至少一条 result。图表额外给 label。|
|块|文本用字符串或逐段数组。表格用 table 二维数组和 row_quotes，首行为表头，此后每行绑定原文。单序列图见 demo.py 的 chart，kind 支持 column、bar、line，值为十进制字符串，row_quote 须精确含类别、值和单位。多系列不可丢系列，可改用完整原生表格或按任务扩展。|
|图片|PDF 截取块用 {"ref":0,"crop":[0.1,0.2,0.8,0.7],"alt":"Fig. 1 ..."}，坐标为左上原点的左右端点和上下端点，顺序为左、上、右、下。ref 是本页 evidence 从 0 起的索引。原始 PNG/JPEG/TIFF 用 asset 路径与 sha256 代替 crop，仍给 ref 和 alt。图片与图注是否相符须看原件。|

## 如何复核

- adapt.py 读取真实母版链，按标题、正文、图表角色形成候选。剔除越界、保护区、冲突、放不下的组合，再按空槽、字号落差、图幅浪费与顺序评估。最多六块，组合过多时锁定布局或位置。fit 是中英文字符宽度估算，不能替代渲染。默认拒绝竖排占位符。
- paper.py、package_io.py 直接写 OOXML，文本继承目标几何、主题字体及颜色。来源、桥接、讲稿写入备注。assets.py 按短板比例居中，chartdata.py 逐项核对缓存与嵌入工作簿。sources.py 校验引文、数值和单位，不自动裁决因果或译文。图表坐标值需人工检查。
- 同模板原位模式仅限简单占位符或文字形状。复制计划，mode 设 edit，base 指向有内容的原稿，删 starting_deck，逐页将 blocks 改为实际 idx 对应的 slots、sizes 改 points。运行 python3 paper.py build PLAN NEW_DIR。检查未替换的原文与备注，不迁移原有图层。lineage 与 finish 以目标占位符为核验前提，独立形状需用 review.py 另行核对。
- lineage.py 比对每页 layout、master、theme、占位符、文字与媒体、原稿去向。review.py 渲染并检查页码与空页。finish.py 对照 PDF 文字、字体资源、图表区域、文件摘要及页级证据。direct_MAE 为空表示没有独立的直接渲染。字号、行距、印刷对比度、主题装饰、字体替换及科学理解仍须逐页核对。
- 产物目录含 presentation.pptx、presentation.pdf、slideN.png、evidence.json、audit.json、lineage.json、render.json、comparison.json、resolved.json、versions.json、result.json。原件按摘要识别，重跑时保留相对路径。若原工单输出结构不同，调整交付映射。可用 --extra 提供补充 JSON，禁止覆盖受保护的标识、证据和文件路径。
- 失败先检查异常指出的页码、来源与位置，修计划后换目录重跑。加密文件、宏、签名、复杂交互、合并单元格、有外部链接的图表、严格原位的 SmartArt 和音视频需专门处理。模板缺少可用槽时不会假造继承。未检测到字体不代表不存在，检出字体名也不证明逐字使用正确。升级时保留三个样例、固定编号消融与反例测试，分别对比各版本记录。

源代码沿用本仓库 ppt-6ad93034 的 OOXML、证据、图表和渲染模块，新增模板决策、逐页继承回读、图片绑定、原稿覆盖、导出对照及回归测试。本目录可独立运行，无需下载旧项目。
