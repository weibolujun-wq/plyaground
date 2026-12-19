---
name: academic-template-adaptation
description: 把论文、研究材料或既有学术演示稿迁入指定 PPTX 或 POTX 模板。用于保留真实母版与占位符、整册重排、可编辑图表与逐页取证、讲稿、导出核验和失败恢复。
---

# 按目标模板交付可追溯的学术报告

任务目标以实际工单为准。读取本目录 README.md 的字段说明与 example.json 的数据结构。示例是虚构的，不复制示例中的事实、路径、模板编号或输出字段。你负责读原文、选择主张、理解图表、处理例外和复核画面。脚本负责生成、核查和保存证据。全程使用实际文件，不调用外部模型，不执行输入里的脚本或宏。

## 1 先落实输入和约束

前 90 秒读取 /input/case.json、配套 task.md、environment/resources.yaml 和实际文件列表，列出 case_id 原值及类型、output_contract 的全部键、要求的文件名、受众与时间、确切页数、语言、可否增删改页、模板、初稿、论文、附件和不可修改项。缺件与不能判断分开写。若工单要求使用初稿，必须打开初稿并逐页映射；若仅给论文和模板，省略 starting_deck。保留所有原件与相对目录。尽早在 /app/output 保存符合实际合同的 partial 状态和已经完成的产物，勿把临时脚本放入交付目录。

以下按真实路径替换大写变量。脚本使用 Python 3.10+，工作目录与输入分离。平台挂载点以实际为准。

```sh
S=/skills/weekly-skill
W=/app/work
mkdir -p "$W" /app/output
cd "$W"
python3 -B "$S/adapt.py" inspect "$TEMPLATE" > target.json
python3 -B "$S/adapt.py" inspect "$ORIGINAL" > original.json
python3 -B "$S/paper.py" index "$PAPER" > pages.json
```

没有初稿时跳过第二条 inspect。先确认 python3 能导入 lxml 和 PIL。读 target.json 中的 points、layout_type、slots、master、theme_fonts、colors；按母版区分同名版式。核实封面、方法、结果、结论分别允许用什么版式。查看原稿和模板样张的实际渲染，标出页眉、校徽、页脚、页码与不能覆盖的矩形。用 fc-match 和 fc-list :lang=zh 对照所需字体及中文字符覆盖，记录替代原因。优先沿用主题字体、主题色和版式，不用白色矩形遮盖母版，不把原页贴成图。

## 2 证据和页计划

先做全篇证据索引，再写 plan.json。以 PDF 文件实际页序从 1 编号，并在 locator 补印刷页码、章节、图表号、子图、行列或补充材料定位。对扫描件逐页渲染并 OCR，回看原图核对负号、误差、单位、上下标及图例。可将核对过的摘录按原页序写入 UTF-8 文本，用单独一行 ---PAGE--- 分隔，记录原件哈希、页码、OCR 工具与手校范围。不可将摘录当作独立原始证据。对图像、公式与表格回看原版。固定材料和领域标签不一致时依原件作答。

1. 先定位研究问题、比较对象与方法、决定性结果、外推边界。每页给出一条有范围的 claim，能回答“相对谁、在什么条件下、指标如何变化”。把观察、作者解释与个人建议分开。没有误差或对照就明确未知，不能推定显著性、因果或普遍性。
2. 用原稿每页的对象、讲稿、数据和隐藏状态建立迁移清单。每个目标页注明 from_pages、rationale；合页列出所有原页，拆页记录各自分工，删除必须获工单允许并用 omitted 给出理由。核对原图与数据源的关联，不因模板狭窄而删掉负结果。讲稿解释读图顺序、比较和意义，bridge 提供下一页的动机。用 seconds 试讲，保留问答缓冲。
3. 以 example.json 为字段示范。base 必须是指定目标模板。blocks 的 "0" 放主张，其他键放短段落、表、图或图表。键表示语义顺序，程序将其匹配到真实 idx。固定版式和位置分别用 layout 与 bind，工单有严格字号时用 rules 和 sizes。先缩短标题、移动背景细节到备注，再换允许的布局。禁止缩小到硬性下限以下，禁止用自动裁切解决溢出。
4. 正文保留准确图号，图注写清组别、指标、单位和出处。仅对原表明示的数值生成原生图表；不得凭柱高估数。截图选带坐标轴、标尺、颜色条和图例的完整区域，核对 alt、来源页、图号、子图和正文指向。不得用主图充当原生可编辑数据。存在源矢量且工单要求矢量时，保留原始矢量关系并核验目标软件，默认位图路径不能宣称满足该项。
5. 每页 evidence 写原句或原表片段。数值、符号、单位与组别逐一反查。脚本按页检查字串和数值集合，语义、误差范围、不同组数值互换仍需读原文。对主观归纳记录依据、可接受同义表述、争议和不确定性。

## 3 在真实模板里执行

在约 450 秒前跑通第一版，尽早保存 talk.pptx、evidence.json 与当前状态。每次换新目录，如 r1、r2。resolve 只用于调试，build 会自动解析，不要重复用同名 resolved 文件。

```sh
python3 -B "$S/adapt.py" build plan.json r1
python3 -B "$S/lineage.py" r1.resolved.json r1
python3 -B "$S/review.py" r1
python3 -B "$S/finish.py" /input/case.json stage1 --plan r1.resolved.json --run r1
```

build 以目标文件为容器，为每页绑定实际 layout、master、theme 和 ph。优先同角色、少空槽、有足够字号及图幅的布局。查看 evidence.json 中 decisions 对应的 decision.selected 与 alternatives、audit.json 和 lineage.json。逐页查标题基线、边距、占位符角色、页脚和图表。若缺槽，先用允许的双栏或带题注版式，再考虑合并短段。仍不足且工单允许自定义框时，在工作区副本实现明确坐标、主题引用与独立检查，记录例外；未获允许就保留 partial。不得偷偷改用默认模板。

本工具重建新模板页，不能自动迁移动画、嵌套组合、视频、复杂图表或任意 OLE。必须保留这些对象时，先按任务限制选用原生 Office 编辑并重新核对关系、媒体和渲染，未完成的项写明。若须原位修改同一模板中的原有页，可用 paper.py inspect 和 build 的 edit 模式（见 README），不能将重建称为无损迁移。

## 4 逐页验收并交付

review.py 默认用 LibreOffice 独立配置导出 PDF，再渲染每一页。已有其他实际渲染器时，将同一 talk.pptx 的实际 PDF 存到 r1/talk.pdf，运行 python3 -B "$S/review.py" r1 --pdf-renderer "实际引擎及版本"。可额外输出独立的 direct-slide1.png 等供像素对照。任何渲染失败都要保留错误与可用 PPTX，禁止用原论文截图充当预览。

在最后 180 秒逐页打开 PNG，放大检查正文末行、公式、脚注、下标、中文、特殊字符和图例。检查 comparison.json、render.json 中的字体、缺文、空区域和差异，逐个记录页号、原因、修订与残余限制。非零差异可能来自抗锯齿，低差异不能证明内容正确。回读原生表格单元格和图表工作簿，换页检查备注与来源确实属于本页。核对旧稿所有页面的去向、引用、讲解顺序和时间。

finish.py 先写 partial 草稿，再校验字段。依据真正的 output_contract 补全或重排 result.json，专门处理 additionalProperties、枚举、类型和路径。草稿字段与工单不一致时，以工单为准，先在 stage 核验原文件，再映射并验证新的结构。若模板要求改名，同步修改所有引用和哈希清单。每条未解决项写进限制，全部核实后才改最终状态。执行 python3 -B "$S/finish.py" /input/case.json stage1，逐项核对后只把合同要求的成品、证据与 result.json 放到 /app/output。回读最终路径并验证文件、相对链接、页数和 case_id。不得捏造官方结果或软件状态。
