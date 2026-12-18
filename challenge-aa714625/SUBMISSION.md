# 科研图导出与产物复核 V2

## 好任务

论文图稿在预览窗口里完整，保存为印刷文件时却可能改变尺寸、丢失字体或裁掉刻度。这个工具面向已有 make_figure() 与明确技术规范的情形，重绘原图并回读文件。科学数据分析、重设计、缺失原始图像的细节恢复及商业印前软件认证不在范围内。

## 好作品

入口 SKILL.md 负责要求映射、目视检查及案例 result.json 交付。export_artwork.py 调用已有作图函数、设置尺寸与字体、分格式导出。preflight.py 回读字节和实际渲染，按项报告要求值、测量值和判定。example.py 与 example.json 是自制接口示范。使用 Python 3.10+，安装环境已有的 Matplotlib 3.7+、Pillow 10+，PDF 需 PyMuPDF 或 pypdf 与 pypdfium2，EPS 需 Ghostscript。没有渲染器时报告失败。

在脚本目录中运行以下命令，demo 必须为新目录。

```sh
python export_artwork.py example.json example.py demo
python handoff.py example.json example.py demo
python -B -m unittest -v test_export.Checks stress.Stress stress.Variants test_repairs.Repairs
```

例子要求 101.6 × 76.2 mm、300 dpi、LZW、RGB。按定义预期是 1200 × 900 像素。此为验算目标，实际数据以 demo/preflight.json 为准。二次使用时把示例路径换成真实要求和脚本，不套用示例数值。

## 好效果

公开资源清单的 resources 为空。以下均为自制验证。使用 Matplotlib 3.10.6 和 Pillow 12.0.0，PDF 经 pypdf 解析及 PDFium 渲染，EPS 经 Ghostscript 的 WebAssembly 版本渲染。本地通过外部适配器调用该渲染器，部署时默认用系统 gs。对同一张 Detector A 折线图逐张查看了三种成品的预览，标题、两轴标签、刻度和三个数据点均可见。三份预检报告的 SHA256 均与实际文件一致。

| 成品 | 实测尺寸 | 实际读取结果 |
|---|---|---|
| TIFF | 101.6 × 76.2 mm | 1200 × 900 px、双轴 300 dpi、RGB、LZW |
| PDF | 101.6 × 76.2 mm | 可提取标题、CIDFontType2 嵌入、最小描边 0.8 pt |
| EPS | 101.6 × 76.2 mm | Type 42 字体定义、最小线宽指令 0.8 pt |

上列测试命令实跑 45 项全通过。首组核查路径、后缀、错尺寸、双轴 dpi、压缩、颜色、大小、空白和损坏文件及两种矢量格式。第二组用越界文字、缺字、透明损失、低采样源图、Type 3 限制、篡改字体、灰度压缩、字体回退、矢量混入位图和未知要求做十轮检查。第三组换用 CMYK、600 dpi、RGBA、字体限制、嵌图、希腊字母、细线、外置图例、半透明区间和纯矢量约束。第四组验证图层合成、图稿与报告不一致、案例编号与必填字段、混合单位、相对路径和拒绝覆盖。另将三种成品分别对照错误的宽、高和字节上限，并为 PDF 指定错误标题，全部十次均被拒绝。

旧版在默认图例的 EPS、透明度 0.35 的网格 EPS、禁止透明的图例 PDF 上均报告失败。V2 的 composite.py 在纯色底上计算等效颜色，比较合成前后的局部像素差。三例原样重跑通过，另两例在浅蓝底上同时加入网格和图例，EPS 与 PDF 均通过。半透明数据曲线或交叠色块无法安全合成时，测试确认会报错。另以 85 × 57 mm 和 180 × 112 mm 分别导出三种格式，六份成品均通过 handoff.py 回读。

handoff.py 复算输入与成品摘要、重新渲染和比对报告，复用原始绘制记录中的源对象数据。EPS 文字识别依赖 fontTools 对标准字形名的映射。案例结果仅校验编号和显式必填键，须按实际 output_contract 另核全部字段。未运行平台隐藏案例、商业应用或印刷打样。

自动检测存在边界。位图线宽不能从元数据直接获得，源对象证据已标注。PDF 复杂嵌套资源、特殊字体、EPS 自定义操作符、印刷色彩配置和视觉遮挡需补充检查。正式交付前必须依实际案例逐项复核，不能单凭 all_pass 判断画面正确。
