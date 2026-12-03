# PDF 文献文档解析 Skill

面向科研 PDF 的可复核解析器：把双栏论文还原成正确阅读顺序的正文、章节层级、表格网格、公式与参考文献，并为每段文字、每张表格保留页码与 bbox，使每条结论都能回到原文核对。

本仓库是"玻尔产品赛 08 题 · 文献文档解析：科研阅读"的参赛作品（[赛题页](https://play.bohrium.com/challenge/product-arena-08-3027d350)）。可直接提交的作品是 [`pdf-literature-parser/`](pdf-literature-parser/)，其余目录是可复现证据。

## 作品结构

```
pdf-literature-parser/     # 提交给平台的 Skill（20 个文本文件，139 KB）
  SKILL.md                 # 用途、触发条件、流程、字段、限制、失败处置、最小示例
  requirements.txt         # 依赖与实测版本
  scripts/main.py          # 唯一入口：python /skills/weekly-skill/scripts/main.py
  scripts/pdfdoc/          # 行级版面、表格网格、公式、OCR、编排、符号词表
  assets/                  # 问答模板、result.json 的 JSON Schema
  references/              # 版面阈值、输出字段说明
report/REPORT.md           # 方法、对照评测、失败模式、复现步骤
logs/SESSION-LOG.md        # 开发过程的操作与结果节选
eval/                      # 评分脚本、案例生成器、提交自检（28 项）
cases/                     # 合成案例真值（PDF 不随仓库分发）
```

## 快速开始

```bash
python -m pip install -r pdf-literature-parser/requirements.txt

# 沙箱内（读 /input，写 /app/output/result.json）
python /skills/weekly-skill/scripts/main.py

# 本地
python pdf-literature-parser/scripts/main.py --input ./cases --output ./out --work ./work
python pdf-literature-parser/scripts/verify.py --pdf paper.pdf --document out/parse/document.json
```

`result.json` 含 `case_id`、`status`、`answers[]`（带 `page/bbox/verified` 的证据）、`main_result`（标题、作者、章节、表格、公式、参考文献）、`sources[]`、`quality` 与 `uncertainties`。

## 评测摘要

受控双栏案例（3 页，行级交错内容流，合成材料）上，词级序列 F1 为 **0.990**、完整句回收率 **1.000**；`pdftotext -raw`、`pdftotext -layout`、`PyMuPDF get_text()` 三种基线均为 **0.631**。同一案例的 5×5 两级表头表格逐格正确（46/46，`merged_cells=3`），bbox 回读自洽校验 `verdict=pass`（相似度 1.000）。

真实论文与扫描件的表现、误差来源与已知限制见 [report/REPORT.md](report/REPORT.md)。合成案例由 `eval/tools/make_stress_case.py` 程序生成，真值逐段逐格保存，可完全复现。

## 第三方材料说明

`cases/` 只保留合成案例的真值（`ground_truth.json`）与生成脚本；评测中使用的 ACL 2020、YOLOv4（arXiv:2004.10934）、LoRA（arXiv:2106.09685）原文 PDF 不随仓库分发，可从各自官方渠道获取后按 `report/REPORT.md` 的步骤复现。

## 许可

代码与文档以 MIT 许可发布；合成案例与真值同样可自由复用。

> 平台技能导入：仓库另含 `.claude/skills/pdf-literature-parser/`，与 `pdf-literature-parser/` 内容一致，供 Playground 的技能导入入口使用（该入口按 `.claude/skills/*/SKILL.md` 查找）。

## 作品清单

本仓库收录两件 Product Arena 作品，均含 SKILL.md、脚本、负例测试与 GITHUB_URL.txt：

- `pdf-literature-parser/` — 阅读01｜文献文档解析（PDF 结构化解析、证据锚点、契约路由）
- `literature-translator/` — 阅读03｜文献翻译（术语表驱动双语段落对照 + 译文自检）
- `nanopublication/` — 阅读14｜Nanopublication（断言拆解 + 证据绑定 + 来源追溯 + TriG 导出）
- `knowledge-graph/` — 阅读15｜文献知识图谱构建（实体+关系抽取 + 证据绑定 + 图导出）
- `knowledge-graph/` — 阅读15｜文献知识图谱构建（实体+关系抽取 + 证据绑定 + 图导出）
- `intro-writing/` — 写作08｜引言与相关工作写作（背景/相关工作/缺口/贡献/引用锚点）
- `method-writing/` — 写作09｜方法与实验章节写作（方法/参数/结果/统计/可复现）

平台技能导入入口按 `.claude/skills/*/SKILL.md` 查找，两件作品在 `.claude/skills/` 下均有镜像。
