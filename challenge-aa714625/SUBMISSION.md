# 科研图导出与产物复核（验证中）

## 好任务

论文图稿在预览窗口里完整，保存为印刷文件时却可能改变尺寸、丢失字体或裁掉刻度。这个工具面向已有 make_figure() 与明确技术规范的情形，重绘原图并回读文件。科学数据分析、重设计、缺失原始图像的细节恢复及商业印前软件认证不在范围内。

## 好作品

入口 SKILL.md 负责要求映射、目视检查及案例 result.json 交付。export_artwork.py 调用已有作图函数、设置尺寸与字体、分格式导出。preflight.py 回读字节和实际渲染，按项报告要求值、测量值和判定。example.py 与 example.json 是自制接口示范。使用 Python 3.10+，安装环境已有的 Matplotlib 3.7+、Pillow 10+，PDF 需 PyMuPDF 或 pypdf 与 pypdfium2，EPS 需 Ghostscript。没有渲染器时报告失败。

在脚本目录中运行以下命令，demo 必须为新目录。

```sh
python export_artwork.py example.json example.py demo
python -B test_export.py -v
```

例子要求 101.6 × 76.2 mm、300 dpi、LZW、RGB。按定义预期是 1200 × 900 像素。此为验算目标，实际数据以 demo/preflight.json 为准。二次使用时把示例路径换成真实要求和脚本，不套用示例数值。

## 好效果

准备了十项可重复测试，覆盖路径、后缀、尺寸、双轴分辨率、压缩、颜色、大小、空白与损坏文件、PDF 和 EPS。开发阶段探测了 Matplotlib 3.10.6 和 Pillow 12.0.0。一次本地 TIFF 调用发生进程异常，后续环境断开，尚无完整的三格式测试结论。未取得官方案例原件，未测商业应用兼容性，不声称测试通过或取得平台分数。

自动检测存在边界。位图线宽不能从元数据直接获得，源对象证据已标注。PDF 复杂嵌套资源、特殊字体、EPS 自定义操作符、印刷色彩配置和视觉遮挡需补充检查。正式交付前必须依实际案例逐项复核，不能单凭 all_pass 判断画面正确。
