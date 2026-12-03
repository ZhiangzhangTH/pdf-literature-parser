---
name: method-writing
description: 依据实验配置与运行记录撰写论文方法与实验章节，产出方法步骤、环境、参数、数据集、基线、指标、结果、重复、统计、局限与可复现性，并校验数字来源。
---

# 方法与实验章节写作 Skill

## 0. 用途

依据实验配置、运行记录与训练脚本，撰写严谨、可复现的方法与实验章节。输出题面要求的十一个字段，所有实验数值必须能从材料回溯，不虚构实验数据。

## 1. 触发条件

需要撰写方法、实验设置、结果分析章节时使用。不用于引言、润色或文献总结。

## 2. 流程

```bash
python /skills/weekly-skill/scripts/main.py
```

1. `python scripts/main.py --input /input --output /app/output --work /app/work`
   - 读取 `/input` 下材料（config.json / run.txt / train.py 等），写出 `work/draft.json`（十一个字段为空 + `_material`）。
2. 模型按 §3 规则写满 `draft.json`。
3. `python scripts/main.py --finalize` 校验字段齐全、数字可回溯，组装 `result.json`。

## 3. 写作规则

- `method_steps`（list）：方法整体框架与算法流程，含关键模块与设计依据。
- `environment`（list）：软硬件环境、依赖版本。
- `parameters`（list）：关键超参数、变量定义、输入输出。
- `datasets`（list）：数据来源、规模、预处理、划分。
- `baselines`（list）：对比方法及选取理由。
- `metrics`（list）：评价指标及定义。
- `results`（list）：真实实验数值与结论，不得虚构。
- `repetitions`（dict）：重复次数、种子、方差。
- `statistics`（dict）：显著性检验、置信区间、均值±方差。
- `limitations`（list）：方法局限与适用边界。
- `reproducibility`（dict）：复现所需的环境/参数/数据/命令。

所有数字必须能在 `_material` 中找到来源；找不到的会被 `finalize` 标入 `uncertainty`。

## 4. 异常处理

- 材料缺失：相关字段置空并说明，不编造数值。
- 实验数值不确定：标 `uncertain`，不写成确定事实。
- 区分"报告结果"与"原因分析"，后者需与材料证据对应。

## 5. 输出

`/app/output/result.json` 含 `case_id`、`status` 及上述十一个契约字段，另含 `sources`、`uncertainty`、`missing_information`。

## 6. 限制

正文语义质量取决于运行本 Skill 的模型；本 Skill 负责结构、字段与数字来源校验。
