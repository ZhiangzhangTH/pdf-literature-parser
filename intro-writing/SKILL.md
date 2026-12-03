---
name: intro-writing
description: 依据真实科研材料撰写论文引言与相关工作章节，产出背景、相关工作、研究缺口、贡献与引用锚点，并做引用可追溯性检查。
---

# 引言与相关工作写作 Skill

## 0. 用途

依据给定科研材料（笔记、参考文献、稿件骨架），撰写结构完整的论文引言与相关工作章节。输出五个题面要求的字段，每个论述都有真实文献锚点支撑，不虚构研究空白、文献或贡献。

## 1. 触发条件

需要撰写引言、相关工作、研究背景与贡献时使用。不用于正文方法、实验或润色。

## 2. 流程

```bash
python /skills/weekly-skill/scripts/main.py
```

1. `python scripts/main.py --input /input --output /app/output --work /app/work`
   - 读取 `/input` 下所有材料（notes.md / refs.json / manuscript 等），写出 `work/draft.json`（五个字段为空 + `_material` 材料索引）。
2. 模型按 §3 规则把 `draft.json` 的五个字段写满。
3. `python scripts/main.py --finalize --input /input --output /app/output --work /app/work`
   - 校验字段齐全、引用锚点可回溯，组装 `result.json`。

## 3. 写作规则

- **background**（dict，含 `text`）：交代研究背景与重要性，说明问题意义，引用真实文献。
- **related_work**（dict，含 `text`）：按主题/方法组织相关工作，比较优势与局限，引用真实文献。
- **research_gap**（dict，含 `text` 与 `gap` 列表）：从已有工作识别未解决问题；缺口必须有文献依据，不得虚构。
- **contributions**（list of str）：本文拟解决的贡献，每条对应一个研究问题。
- **citation_anchors**（list of dict）：每条 `{source_id, quote, claim}`，`source_id` 必须指向 `_material` 中存在的材料，`quote` 逐字取自材料。

正文引用（`[n]`、`(2024)`、`作者 et al.`）必须能在 `citation_anchors` 中找到对应锚点；找不到的标入 `uncertainty`。

## 4. 异常处理

- 材料缺失：`background` 等字段无法撰写时置空并在 `uncertainty` 说明，不编造。
- 引用无法核实：该引用标 `uncertain`，不写假页码/假 DOI。
- 区分"已有研究结论"与"本文拟解决问题"，后者只出现在 `contributions` 与 `research_gap`。

## 5. 输出

`/app/output/result.json` 含 `case_id`、`status`、`background`、`related_work`、`research_gap`、`contributions`、`citation_anchors`、`sources`、`uncertainty`、`missing_information`。

## 6. 限制

正文语义质量取决于运行本 Skill 的模型；本 Skill 负责结构、字段、引用可追溯校验，不代写学术结论。
