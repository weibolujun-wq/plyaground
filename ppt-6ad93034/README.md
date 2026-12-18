# 学术汇报的生成、定点修改与复核

针对有明确页数、受众与时限的学术汇报。适用于有真实论文或可引用材料、可用母版、OOXML 演示稿的场景。先看 SKILL.md 选择模式。Agent 负责取舍、语义、工单和视觉判断，代码负责检查计划、执行编辑并重读产物。

## 安装和入口

运行时优先复用平台已有工具。独立环境可使用 Python 3.10+，从 PyPI 安装下列包。演示模板来自 python-pptx 包内默认模板，只用于本地自测，无需下载其他模板。示例数据为自制。无需个人路径、密钥或在线服务。

```sh
python -m pip install "lxml>=4.9" "Pillow>=10" "pypdf>=4" "pypdfium2>=4" "python-pptx>=1.0" "XlsxWriter>=3" "reportlab>=4" "jsonschema>=4"
python -B demo.py demo
python -B review.py demo/v1
python -B review.py demo/v2
python -B example_run.py table-demo
```

| 组件 | 用途及边界 |
|---|---|
| paper.py、package_io.py、sources.py | 基于本仓库论文汇报工具调整。用 lxml 处理无宏、未加密、无数字签名、受信任的 PPTX。保留实际版式关系，按摘录核对数值。复杂组合对象或自定义放映需另核。 |
| chartdata.py | python-pptx 与 XlsxWriter 生成单系列分类图和工作表，核实来源行、数据缓存和单元格。无这些包时可用原生表格。 |
| scope.py | 只对唯一文本锚点打补丁。默认保留旧备注。报告修改的 ZIP 部件和页号。不能自动处理跨段富文本、动画或母版对象。 |
| review.py | Linux 默认使用系统 LibreOffice Impress 和已安装字体。pypdf 读 PDF，pypdfium2 与 Pillow 渲染；也可使用 PyMuPDF 或系统 Poppler。pdffonts 可选。无法导出时保留缺口说明。 |
| deliver.py | 输出核验与版本归档。jsonschema 可选，不能解析的约束交人工复核。对特殊字段要求，按实际契约复核后修改结果，并重新验证。 |
| test_paper.py、test_edit.py | 单元测试。reportlab 仅用于测试生成含表格文字的 PDF 页面。 |

## 一次最小调用示例

在包根目录执行上述 demo.py，参数是尚不存在的目录。输入 example.txt 为两页虚构冷却实验，example.json 规定最多四页、180 秒，demo.py 将原生表格槽改成带单位的柱图并生成局部编辑计划。运行后可查阅 demo/chart.json、demo/edit.json 了解两种接口。版本 v1 到 v2 仅修改第 3 页标题，原稿始终保留。完整结果例子需要一个案例契约，见下方调用，勿用这个文件代替正式输入。

```sh
python -c "import json; print(json.dumps(dict(case_id='illustrative-cooling',output_contract=['case_id','status','editable_source','export_artifact','content_map','compliance_checks','exceptions'])))" > demo/case.json
python -B deliver.py demo/case.json demo/staged --plan demo/edit.json --run demo/v2 --previous demo/v1
python -B deliver.py demo/case.json demo/staged
python -B -m unittest -v test_edit
python -B test_paper.py demo/base.pptx -v
```

示意输出节选如下，完整报告还有证据、检查和限制字段。示例只演示接口。

```json
{"case_id":"illustrative-cooling","status":"partial","editable_source":"presentation.pptx","export_artifact":"presentation.pdf"}
```

脚本以非零退出码标记失败。锚点不唯一时重新 inspect，核对旧文、页号、元素 ID 和版本摘要。引用不匹配时回看真实页，勿通过删除检查或改原始数值过关。缺字时查 fc-match 和 PDF 实际字体并重渲。调整图表或字体后务必生成新版本。页级证据里保留的是定位和短摘录，复现需原始输入按 plan.json 的相对路径关系可用。无法获得原件不能声称已独立复现。

## 局限

不从低分辨率位图读精确坐标，不自动确定实验因果或推断统计显著性。未对受保护演示、泛化到所有 Office 扩展、跨软件动画和特殊字体做兼容性保证。字体与版式需逐页查看。中英翻译、前后对照及科学结论由 Agent 按真实材料复核。
