# 论文转学术 PPT  1.0.0

## 好任务

研究人员准备限时组会时，最费时的往往是核实一页里哪句话由哪组实验证据支持，以及换模板之后数字、图例和备注是否还在。这里解决一个明确问题：给定论文、真正的母版或起始稿、听众和时间，如何把核过的主张放进可继续编辑的幻灯片，并留下能定位到原页的证据。

由 Agent 判断研究贡献、取舍和科学含义。程序核对摘录、页码、数值、版式和文件结构。适用于带可读正文的 PDF、以换页符或单独一行 ---PAGE--- 分页的 UTF-8 文本、未加密且无宏的 PPTX/POTX。没有论文原页时不补造数据。复杂动画、组合图元、跨母版的自动迁移、原生公式重排、扫描件识别和图表数据重建需另作处理。

## 好作品

入口为 SKILL.md。sources.py 读取原页、核查定位和数值、从指定 PDF 区域取图。package_io.py 处理 OOXML 关系、版式继承和备注。paper.py 先审计划，再编译原生文本和表格，保留母版、主题和布局，回读检查页序与备注。review.py 复核文件哈希、导出预览和检查指定结果结构。example.json 是可修改的页计划，example.txt 是独立编写的教学材料。

在有 Python 3.10+ 的环境使用。核心编译依赖 lxml，PDF 文字需 pypdf 或 PyMuPDF，图像与预览用 Pillow、pypdfium2 或 PyMuPDF，默认 Office 导出用本机 LibreOffice 的 soffice。结构化契约检查可装 jsonschema。最小示例可使用安装包自带的空白模板，仅取其模板文件。正式案例直接使用给定文件。离线评测先检查预装工具。另建本地环境可用以下命令。

```sh
python -m pip install lxml Pillow pypdf pypdfium2 jsonschema reportlab python-pptx
python -B example_run.py demo-work
python -B test_paper.py demo-work/base.pptx -v
python -B review.py demo-work/demo
```

若自行指定空白模板，运行 `python -B example_run.py demo-work compatible.pptx`，示例依赖标题页、标题内容页、双栏页分别为 slideLayout1、2、4，标题索引 0，内容索引 1 或 2。任意新模板先用 inspect 查实际名称与槽位。新分析在工作副本上运行，命令及改稿规则见 SKILL.md。原文路径相对计划文件。输出目录须为新路径。异常后先更正计划再重跑。

示意输出为 4 页、150 秒，第三页以原生表格显示光面套筒 12 min、带翅片套筒 9 min，来源是教学材料第 2 页表 1。仅比较同一风速下的中位数。结果不可推广到其他风速。内部文件包括 talk.pptx、逐页 evidence.json、版本和版面复核项 audit.json。预览另产生 render.json、逐页 PNG，Office 路径另有 talk.pdf。最终 result.json 需依据实际工单填充。

## 好效果

使用 Python 3.12.16、lxml 6.1.1、Pillow 13.0.0、pypdf 6.21.4、pypdfium2 5.13.0、ReportLab 4.4.10 和本地空白版式运行。18 项测试全部通过，含可复现重建、时间与页限、错页、温度单位、错表号、调换数值、把示意当本文结果、重复备注、页脚保护、占位符缺失、改稿、证据被改、编号类型、字号、替换样板页及合成 PDF 裁图。

可重现的反例是把两行的 12 和 9 对调。只校验数值集合会放行，增加逐行原文匹配后可拒绝，见 test_06_swapped_values。该检查仍不能代替原文语义复核。若同一行有多列，还需按列核对次序、误差和单位。

本地使用 Artifact Tool 2.8.260 独立读入并逐页渲染新建和改稿样例。替换第三页标题后只该页的预览发生变化，另外三页逐字节一致。复查结果页有一张可编辑表格。最终重建的 4 张预览与已查看版本一致。PowerPoint 自动化在本机未能启动，未实测原生放映、LibreOffice 转 PDF、官方固定案例或无 Skill 的基础 Agent。无正式分数和官方增益估计。

维护时更换模板或改动脚本，请保留原文件、计划和修改理由，复跑反例及目标环境渲染。脚本的版面估计只用于发现风险，无法认证科学质量或跨软件显示一致性。
