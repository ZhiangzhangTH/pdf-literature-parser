---
name: knowledge-graph
description: 从科研文献中抽取实体与关系，绑定原文证据与位置，输出可查询的实体表、关系表、三元组与图数据（JSON/CSV），并做实体完整性、关系合法性与来源可追溯性检查。
---

# 文献知识图谱构建 Skill

## 0. 用途

从科研文献中识别实体（论文、作者、机构、研究对象、算法、模型、数据集、评价指标、结论等）与关系（提出、使用、改进、应用、验证、引用、隶属等），为每条实体和关系绑定最小原文证据片段及其位置，消歧同义实体，输出可被图数据库直接导入的 JSON 图与 CSV 表，并做来源可追溯检查。本 Skill 聚焦一个明确方向：**实体识别 + 关系抽取 + 证据绑定 + 图导出**。

四个质量目标（对应题面考点）：

- **抽得全**：覆盖任务要求的实体与关系类别，不遗漏关键对象；
- **绑得住**：每个实体、每条关系都有原文证据片段和位置（页/段/seg_id）；
- **关系对**：关系方向与类型正确，头尾实体真实存在，不产生悬空边；
- **查得回**：实体、关系、证据、论文来源链路完整，可回到原文复核。

## 1. 触发条件

需要从论文中构建知识网络、抽取实体与关系、生成三元组或图数据时使用。不用于整段翻译、润色或 Nanopublication 断言（那用 nanopublication skill）。

## 2. 运行流程

```bash
python /skills/weekly-skill/scripts/main.py
```

流程：extract（脚本自动）→ 模型抽取实体与关系（填 `/app/work/graph.json`）→ finalize（脚本自动校验+导出）。

1. `python scripts/main.py --input /input --output /app/output --work /app/work`
   - 读取材料（PDF 优先，其次 .txt/.md，再次 json 的 text/markdown/content 字段）；
   - 双栏论文按阅读顺序重建段落，写入 `segments.json`（seg_id/page/para）；
   - 生成 `graph-template.json` 与 `graph.json`（占位，无预制答案）；
   - 输出 `result.json`，状态 `partial`。
2. 模型按 §3 规则与 §4 词表，把 `work/graph.json` 的 `entities`、`relations` 填满。
3. `python scripts/main.py --finalize --input /input --output /app/output --work /app/work`
   - 确定性校验（§5）；
   - 组装 `result.json`，导出 `graph.json`（节点+边）与 `graph.csv`（实体表+关系表）。

## 3. 抽取规则

- **实体**：论文、作者、机构、研究对象、算法、模型、数据集、评价指标、结论、方法、任务。同一实体在一篇论文中出现多次只登记一条（`id` 唯一），缩写与全称指向同一 `name` 时用 `canonical` 记规范名。
- **关系**：`head relation tail` 方向不可写反；`head`/`tail` 必须是已登记实体的 `id`，不允许悬空引用。
- **证据**：每个实体、每条关系的 `evidence.quote` 必须是原文真实存在的最小片段（逐字），`seg_id/page/para` 指向该片段所在段。
- **confidence**：原文明确 `high`；部分证据或单一来源 `medium`；推断或存疑 `low`。
- 原文未报告、无法判断、材料冲突的，不要写进实体/关系；改在 `uncertainty` 说明。

## 4. 受控词表

`entity.type` 只能取：

`paper, author, institution, object, algorithm, model, dataset, metric, conclusion, method, task`

`relation` 只能取：

`proposes, uses, improves, applies, validates, cites, affiliated_with, belongs_to, evaluates, achieves, part_of, compares`

字段定义见 `references/field-dictionary.md`，词表语义见 `references/relation-vocabulary.md`。

## 5. 确定性校验（finalize 自动执行）

- 实体/关系 id 唯一、必填字段齐全；
- `type`/`relation` 在受控词表内；
- 证据 quote 能在 `segments.json` 中逐字或模糊匹配（token 重合 ≥ 0.6），匹配不到 → issue；
- 关系 `head`/`tail` 必须指向已登记实体 id，否则记"悬空边"；
- 同名实体出现多个 id → 提示"建议合并"；
- 无实体 → issue；无关系 → 提示孤立节点。

## 6. 输出

`/app/output/result.json`（主结果）+ `graph.json`（nodes/edges）+ `graph.csv`（实体表+关系表）。`result.json` 必须含 `case_id`、`status`、`entities`、`relations`、`triples`、`graph`、`sources`、`uncertainty`，以及题面 `output_contract` 声明的全部字段。

## 7. 异常与降级

- **扫描版无文本层**：segments 为空 → status `failed`，uncertainty 说明"无文本层"，不编造。
- **证据跨图表**：quote 取图/表题注文字，seg_id 指向题注所在段。
- **找不到证据片段**：该实体/关系标 issue，保留原样，不删、不改写。
- **关系方向不确定**：标 `low` 置信度并在 uncertainty 记录。
- **字段缺失**：写进 checklist，不填占位假值。

## 8. 限制

- 语义抽取质量取决于运行本 Skill 的模型；本 Skill 负责结构、锚点、词表与校验。
- 图导出使用 JSON（节点/边）与 CSV 两种形态，便于图数据库与表格工具直接导入。
- 页中全宽元素（页底跨栏表格）可能被提前到页首，属已知边界情况。

## 9. 最小示例（示意，非正式案例）

```json
{
  "case_id": "demo",
  "status": "success",
  "entities": [
    {"id": "e01", "name": "BERT", "type": "model", "canonical": "BERT",
     "evidence": {"quote": "use BERT as the encoder", "seg_id": "p2-s003", "page": 2, "para": 3}}
  ],
  "relations": [
    {"id": "r01", "head": "e01", "relation": "uses", "tail": "e02",
     "evidence": {"quote": "use BERT as the encoder", "seg_id": "p2-s003", "page": 2, "para": 3}}
  ]
}
```

示意输出仅说明接口，不冒充正式案例结果。
