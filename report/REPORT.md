# 科研 PDF 文献解析 Skill：实现、对照评测与复核报告

## 1. 交付内容

| 交付物 | 位置 | 说明 |
|-|-|-|
| Skill 本体 | `pdf-literature-parser/SKILL.md` + `scripts/` | 可被 Agent 直接调用的解析器与五个命令行工具 |
| 参考文档 | `pdf-literature-parser/references/` | 版面阈值、输出字段、失败模式 |
| 模板与约束 | `pdf-literature-parser/assets/` | 问答输入模板、result.json 的 JSON Schema |
| 练习案例 | `cases/` | 3 个案例：受控双栏、真实论文、扫描件 |
| 评测与图表 | `eval/`、`report/figures/` | 对照基线的评分脚本、提交自检、指标与图 |
| 开发日志 | `logs/SESSION-LOG.md` | 本次会话的操作与结果节选 |
| 本报告 | `report/REPORT.md` | 方法、证据、限制与复现步骤 |

解析器共 13 个 Python 文件、2 554 行；Skill 目录 20 个文本文件、139 KB，满足平台"≤50 个文件、单文件 ≤500 KB、合计 ≤2 MB"的限制。`eval/check_submission.py` 对此做 18 项内容检查，`eval/check_package.py` 另做 28 项打包检查，当前全部通过。

## 2. 输入与边界

赛题说明中的 3 个固定案例由评测平台在执行时注入（`/input/case.json`、`/input/task.md` 与真实 PDF），本仓库不预置这些案例，也不预置答案。为使 Skill 在提交前可被独立复核，本文另建 3 个**练习案例**，覆盖赛题点名的三类难点：

| 案例 | 材料 | 覆盖的难点 | 是否有真值 |
|-|-|-|-|
| A `case-A-stress` | 程序生成、3 页、双栏、行级交错写入的 PDF | 串栏、通栏表、两级表头合并单元格、公式上下标、页眉页脚、脚注、跨页续表、参考文献 | 有，逐段逐格 |
| B `case-B-real` | ACL 2020 论文（6 页）、YOLOv4（17 页）、LoRA（26 页） | 真实 LaTeX 排版、公式、宽表、大量参考文献、长文档耗时 | 无真值，用自洽校验与结构统计 |
| C `case-C-scan` | 把案例 A 渲染为 150 dpi、JPEG q65 的纯图像 PDF | 无文字层、OCR、扫描件表格与公式 | 以案例 A 文本为参照 |

案例 A 的生成器刻意按"逐行跨栏写入"输出内容流（InDesign/Word 常见），这是 `pdftotext -raw` 与 `PyMuPDF get_text()` 串栏的直接诱因；生成时同步记录每个段落字符串与每个单元格，构成可精确评分的真值。

## 3. 方法

### 3.1 行级版面重建

多数 PDF 库的 block 在这类文件里已经把左右栏的行混在一起，块级分栏无法修复，因此解析器丢弃生产者的分块，只保留 line 及其 bbox。栏缝用 1 pt 直方图寻找，候选栏缝需同时满足：

1. 靠近页面光学中心（偏离 ≤ 0.12 × 页宽）；
2. 跨栏文字高度占全部窄行高度的比例 ≤ 0.45；
3. 沿该竖线存在 ≥ 0.20 × 文字纵向跨度的连续空白。

三条约束分别排除"单栏页被表格单元格切成两栏""通栏摘要导致的伪栏缝""页脚空白导致的伪栏缝"。`quality.column_layouts` 记录每页列数与判定方法（`whitespace_histogram` / `min_coverage_band` / `left_edge_clustering` / `single`），便于复核。

### 3.2 带状 XY-cut 阅读顺序

整宽行（宽 ≥ 0.62 版心，或跨栏且宽于单栏 1.15 倍，或首页上部居中短行）切分横带；带内按列自左向右、列内自上而下。表格与图题注通过 `span_bands` 强制归入通栏带，避免题注被左侧栏吸走；脚注在页内正文之后输出。段落由行距分布重建：断段阈值 = 行距第 25 百分位 + 0.28 × 字号，另加字号跳变、粗体短行、编号起始、悬挂缩进四类断点。

### 3.3 章节、表格、公式

- 章节：按字号/粗体/编号判定标题，编号点号深度决定层级，输出 `level/number/title/page/bbox/parent/path`。
- 表格：把单元格矩形投影到聚类后的 x/y 边界，用二分定位行列索引，得到 `rowspan/colspan`；两级表头按首行跨列识别；跨页续表按"页底 + 下页页首 + 同列数 + 重复表头"合并为 `logical_tables`。
- 公式：按数学字体/希腊字母占比、短行、居中判定；上下标由"字号缩小 + 基线位移"重建为 `x^{2}`、`β_{i}`；右对齐 `(n)` 与公式体分离后保留编号。

### 3.4 字符保真与 OCR

连字（ﬁ/ﬂ）、软连字符、NBSP、Symbol 字体重映射分别计数并写入 `quality.glyph_report`；行末连字符保留并去掉空格（不丢字符），同时给块打 `hyphenated_line_break` 标记。扫描页判定为"文字 < 40 字符且图像覆盖 > 35%"，渲染 200 dpi 灰度图后交给 RapidOCR（离线模型），无 RapidOCR 时回退 tesseract，两者皆无则该页进入 `pages_without_text` 并在 `uncertainties` 说明，不用上下文猜补。

### 3.5 证据锚点

每个 block 带 `id / page / bbox`；表格每个单元格带 bbox。`verify.py` 用 bbox 重新取文并比对（相似度 ≥ 0.97 为通过），`--quote` 可把任意原句定位到页码与矩形；`compose_result.py` 把答案引文逐条定位并写回 `page/bbox/verified`。

## 4. 评测结果

### 4.1 案例 A：受控双栏

同一 PDF、同一台机器，Skill 与三种常见基线对比。"sequence F1"是正文与真值的词级最长公共子序列 F1，既罚漏字也罚错序；"sentence recall"是完整落入输出的真值句子比例；"5-gram recall"度量局部连续性；`head_leak` 是正文中残留的页眉页脚次数。

| 方法 | sequence F1 | sentence recall | 段落完整率 | 5-gram recall | 页眉残留 |
|-|-|-|-|-|-|
| **本 Skill** | **0.990** | **1.000** | **1.000** | **0.994** | **0** |
| `pdftotext -raw` | 0.631 | 0.618 | 0.500 | 0.774 | 3 |
| `pdftotext -layout` | 0.631 | 0.618 | 0.500 | 0.787 | 3 |
| `PyMuPDF get_text()` | 0.631 | 0.618 | 0.500 | 0.774 | 0 |

表格：案例 A 的三张表中，表 1 为 5×5、含 1 个跨行与 2 个跨列表头，Skill 逐格完全正确（46/46 单元格，`merged_cells=3`）；`pdftotext` 不产出任何单元格结构。

其余结构项：章节 8 个（Abstract/1–4/2.1/2.2/References）、编号公式 1 个（`E = αx^{2} + β_{i}`，编号 1）、参考文献 4 条、跨页表 1 组（p2→p3 合并为 5×4）、页眉页脚 4 条被移出正文。

![案例 A 第 2 页：原图与检测结果](figures/fig1_layout_page2.png)

![案例 A 指标对照](figures/fig2_order_metrics.png)

### 4.2 案例 B：真实论文

| 文献 | 页数 | 块 | 表 | 公式 | 参考文献 | 覆盖率 | 耗时 | 自洽校验 |
|-|-|-|-|-|-|-|-|-|
| ACL 2020（双栏） | 6 | 130 | 3 | 0 | 28 | 1.000 | 3 s | 130 块，8 块 < 0.97，均值 0.983；83 格全部相符 |
| YOLOv4（单栏） | 17 | 390 | 8 | 2 | 62 | 1.000 | 10–28 s | 388 块，12 块 < 0.97，均值 0.991；1395 格，24 格不符（98.3%） |
| LoRA（单栏） | 26 | 468 | 14 | 33 | 62 | 1.000 | 19–66 s | 435 块，62 块 < 0.97，均值 0.952；627 格，125 格不符（80.1%） |

耗时随页面缓存与图元数量波动（同一文件重复运行可相差 2–3 倍）；LoRA 第 26 页含 4.6 万条矢量路径，若逐页调用表格模型单页即需 45 s，因此对这类"图元数 > 8000"的页面跳过表格检测，仅保留文字结构。

ACL 论文的题名、三位作者、Abstract 与 7 个一级章节、10 个二级章节均正确还原，单位信息被单列为 `affiliation` 而不并入作者名；参考文献 28 条按作者-年份格式切分。LoRA 的 33 个公式中 15 个字形集合与 bbox 取文不一致，集中在多行公式与大型运算符排版；表格误差集中在"两级表头 + 跨行"的复杂表头，单元格归属出现列偏移。

### 4.3 案例 C：扫描件

| 指标 | 数值 |
|-|-|
| OCR 引擎 / 平均置信度 | RapidOCR / 0.976（三页 0.970、0.983、0.975） |
| 逐段字符相似度（对案例 A 真值） | 均值 0.939，最低 0.925，14/14 段 ≥ 0.9 |
| 阅读顺序 | 第 1–2 页识别为双栏（栏缝 305.0 / 308.1），第 3 页正确回退为单栏 |
| 表格结构 | 未还原（图像页），已在 `uncertainties` 声明 |
| 自洽校验 | `pass_ocr_unverified`（无文字层，无法用 bbox 回读，块数与几何仍经检查） |
| 耗时 | 33–49 s / 3 页 |

OCR 的主要损失是词间空格：RapidOCR 的中文识别模型在紧密英文排版上会把 "are routinely" 识别为 "areroutinely"。逐字符准确率仍高（0.94），但按词检索会失效，因此 Skill 明确标注，并要求涉及数字、符号、表格时对照页面图像核对。

## 5. 对照的公平性

- 三种基线读取同一个 PDF 文件，不经过任何预处理；Skill 也读取同一文件，不依赖真值。
- 基线代表"不加载 Skill 的 Agent"最可能的做法：`pdftotext`、`PyMuPDF get_text()`，以及官方 `pdf` 技能推荐的 `pdfplumber` 思路——它们都输出线性文本，没有栏模型。
- sequence F1 与 sentence recall 只统计正文段落（真值中 role=body/abstract 的段落），不把表格与参考文献计入，避免 Skill 的结构化输出在字数上占便宜。
- 案例 A 是合成材料，绝对数值不代表真实文献的平均水平；案例 B 未设真值，只报告自洽校验与结构统计，不宣称准确率。

## 6. 失败模式与限制

1. **三级及以上分栏**：只检测一条栏缝，第三栏会被并入右栏。`column_layouts.n_cols` 与块坐标可用于发现。
2. **文字绕排图**：图旁短行可能被并入通栏带或错栏；LoRA 第 1 页的图注即出现与正文行交错，本版只能把图注切出为独立块，正文顺序仍需人工复核。
3. **复杂表头**：跨行与多级表头在真实论文中会因列边界聚类偏移而产生单元格错位（LoRA 80%）；案例 A 的规则表头为 100%。
4. **图片型表格**：不做单元格归属，OCR 文本保留但行列信息缺失。
5. **OCR 空格**：如上，词级检索不可靠。
6. **公式**：上下标重建依赖字号与基线；多行公式、矩阵、大运算符会退化为按行文本，`markup` 仅作参考。
7. **加密 PDF**：直接失败并给出 `reason=encrypted_pdf`，不尝试破解。
8. **图元密集页**：矢量路径超过 8 000 条的页（多为复杂插图）跳过表格检测以控制耗时；若该页确有表格，只能从文字层读取内容，行列信息缺失。

以上均写入 `uncertainties` 或 `quality`，不静默通过。

## 7. 复现

```bash
# 1. 依赖
python -m pip install pymupdf rapidocr-onnxruntime
# 2. 重建案例 A 与案例 C
python eval/tools/make_stress_case.py cases/case-A-stress
python eval/tools/make_scan_case.py cases/case-A-stress/stress-2col.pdf cases/case-C-scan/scan-2col.pdf 150
# 3. 解析、校验、评分
python pdf-literature-parser/scripts/parse_pdf.py --input cases/case-A-stress/stress-2col.pdf --out cases/case-A-stress/out-skill --overlay
python pdf-literature-parser/scripts/verify.py --pdf cases/case-A-stress/stress-2col.pdf --document cases/case-A-stress/out-skill/document.json
python eval/score.py --truth cases/case-A-stress/ground_truth.json --output cases/case-A-stress/out-skill --pdf cases/case-A-stress/stress-2col.pdf --json-out eval/score-caseA.json
python eval/make_figures.py
```

案例 B 的 PDF 来自公开论文（ACL Anthology 2020.acl-main.1、arXiv:2004.10934、arXiv:2106.09685），仓库只保留解析产物与校验记录，不再分发原文。

## 8. 与现有 PDF 技能的关系

调研了 GitHub 上公开的 PDF 相关 Skill 与解析器，并据此确定本工作的差异点：

| 参考 | 做法 | 本工作的取舍 |
|-|-|-|
| `anthropics/skills` 的 `pdf` 技能 | 以 `pypdf`/`pdfplumber` 的 `extract_text()`、`extract_tables()` 为主，按库默认顺序拼接 | 库默认顺序在双栏页会串栏；本工作改为行级几何重建，并给出可核对的 bbox |
| 同仓库 issue #1078 | 指出 `pdftotext -layout` 在多页位置型表格上按页重算列宽，导致跨页列漂移 | 本工作用页面内列边界聚类而非字符网格，跨页由 `logical_tables` 合并 |
| Docling / Marker / MinerU | 用学习式版面模型做区域分类与阅读顺序 | 模型精度高但依赖权重、耗时长、难审计；本工作用可解释的几何规则，代价是复杂版式退化（见第 6 节） |
| Camelot 类表格技能 | 依赖 lattice/stream 两种模式抽取表格 | 本工作用 PyMuPDF 的矢量线 + 自建网格重建，保留合并单元格的 rowspan/colspan |

因此本 Skill 的增量不在"再包一层库调用"，而在：行级栏模型、通栏带与题注绑定、合并单元格的网格重建、公式上下标与编号分离、以及每个块/单元格的页码与 bbox 锚点和自洽校验脚本。

## 9. 提交说明

提交给平台的内容是 `pdf-literature-parser/` 目录本身：只有 `SKILL.md`、`requirements.txt`、`scripts/`、`references/`、`assets/`，不含论文原文、答案或运行结果。`cases/`、`eval/`、`report/`、`logs/` 是可复现证据，随仓库保留但不属于 Skill 包。

赛题要求提供可公开访问的 GitHub 链接，并在提交目录根放置 `GITHUB_URL.txt`。本仓库尚未推送至远程（当前环境无 GitHub 凭据），推送后需在根目录写入仓库地址。
