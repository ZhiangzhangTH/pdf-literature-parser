---
name: nanopublication
description: 将科研论文段落拆解为单一可验证断言，绑定最小证据片段与来源位置，输出可机器读取的 Nanopublication 结构与 TriG 导出。
---

# Nanopublication Skill

## 0. 用途

把一篇科研文献中的关键结论拆成若干条各自可判断真假的原子断言，为每条断言绑定真正支撑它的最小原文片段及其位置，记录论文/作者/年份/DOI 等来源元数据，并输出可被下游程序直接解析的 JSON 结构与 TriG 序列化。本 Skill 只做一个明确方向：**断言拆解 + 证据绑定 + 来源追溯 + TriG 导出**。

四个质量目标（对应题面考点）：

- **拆得细**：一条断言只承载一个可判断真假的命题，不把整段话塞进一个字段；
- **对得上**：每条断言有最小充分证据片段，且片段位置（页/段/seg_id）可指出；
- **追得回**：断言→证据→论文→作者→年份→DOI 链路完整，他人能回到原文复核；
- **读得懂**：字段与受控词表固定，JSON 与 TriG 可直接解析，无需人工清洗。

## 1. 触发条件

需要从论文中提取可验证的知识断言、构建知识单元、生成 Nanopublication、或做三元组/结构化导出时使用。不用于整段翻译、总结或润色。

## 2. 运行流程

```bash
python /skills/weekly-skill/scripts/main.py
```

流程：extract（脚本自动）→ 模型起草断言（填 `/app/work/assertions.json`）→ finalize（脚本自动校验+导出）。

1. `python scripts/main.py --input /input --output /app/output --work /app/work`
   - 读取材料（PDF 优先，其次 .txt/.md，再次 json 的 text/markdown/content 字段）；
   - 双栏论文按阅读顺序重建段落，逐段写入 `segments.json`（含 seg_id/page/para）；
   - 生成 `assertions-template.json` 与 `assertions.json`（**占位模板，无预制答案**）；
   - 输出 `result.json`，状态 `partial`，等待断言起草。
2. 模型按 §3 规则与 §4 受控词表，把 `work/assertions.json` 的 `assertions` 逐条填满，`meta` 填论文来源。
3. `python scripts/main.py --finalize --input /input --output /app/output --work /app/work`
   - 确定性校验（§5），逐条判定 `verified/pending/unresolved`；
   - 组装 `result.json`（含 output_contract 全部字段 + case_id + status + sources + uncertainty）；
   - 导出 `nanopubs.trig`。

## 3. 断言起草规则

- 一条断言只含一个可判断真假的命题；复合句中的并列、因果、条件结构要拆开。
- 保留条件与限定范围（"在 X 条件下""相比 Y""数据集 D 上"），不得省略后变成过强命题。
- `claim` 用完整陈述句，主语、关系、对象三者齐备；无法分离时在 `uncertainty` 说明。
- `evidence.quote` 必须是原文中真实存在的最小片段（逐字），并把 `seg_id/page/para` 指向该片段所在段。
- `basis`：直接引用原文结论写 `direct`；由原文推导或跨句综合写 `inferred`，并在 `claim` 里显式标注"推断"。
- `confidence`：原文明确陈述 `high`；部分证据或单一来源 `medium`；推测或存在冲突 `low`。
- 原文未报告、无法判断、材料冲突的，**不要**写成事实断言；改在 result 的 `uncertainty` 里说明。

## 4. 字段与受控词表

`relation` 只能取以下值（小写）：

`proposes, uses, improves, evaluates, achieves, compares, applies, validates, extends, belongs_to, has_property, causes, indicates, associated_with, measured_by, derived_from`

字段定义与用法见 `references/field-dictionary.md`；关系词表语义与例句见 `references/relation-vocabulary.md`。关系方向写反（如"A 被 B 使用"写成 uses）会被 `finalize` 记为可疑。

## 5. 确定性校验（finalize 自动执行）

- 断言 id 唯一、必填字段齐全；
- `relation` 在受控词表内，`confidence`/`basis`/`status` 取值合法；
- `evidence.quote` 在 `segments.json` 中能逐字或模糊匹配（token 重合 ≥ 0.6），匹配不到 → `unresolved`；
- 声明的 page 与绑定段的 page 冲突 → 记为 issue；
- provenance 字段为空 → 记为 issue（来源可追溯是硬要求）；
- 复合句启发式：claim 中出现 2 个以上并列连接词时提示"可能过宽，建议再拆"。

这些检查是机器可复现的，不依赖模型自述。

## 6. 输出

`/app/output/result.json`（主结果）与 `/app/output/nanopubs.trig`（RDF 导出）。`result.json` 必须含 `case_id`、`status`（success/partial/failed）、`assertions`、`triples`、`sources`、`uncertainty`，以及题面 `output_contract` 声明的全部字段。

## 7. 异常与降级

- **扫描版无文本层**：`segments` 为空 → status `failed`，uncertainty 说明"无文本层"，不编造。
- **证据跨图表**：`evidence.quote` 取图/表题注文字，`seg_id` 指向该题注所在段；正文与图表分离时在 uncertainty 说明。
- **找不到支撑片段**：该断言标 `unresolved`，不删、不改写 claim 假装有证据。
- **断言与证据冲突**：两条都保留，标 `low` 置信度并在 uncertainty 记录冲突点。
- **字段缺失**：缺失项标 `pending` 并写进 checklist，不填占位假值。

## 8. 限制

- 语义拆解质量取决于运行本 Skill 的模型；本 Skill 负责结构、锚点、词表与校验，不代做语义判断。
- TriG 使用 `urn:nanopub:<sha1前12位>-<序号>` 作为本地唯一标识，便于跨运行去重；如需正式发布 URI，可替换为 DOIs 或自定义命名空间。
- 页中全宽元素（如页底跨栏表格）可能被提到页首，属已知边界情况。

## 9. 最小示例（示意，非正式案例）

输入 `case.json` 含 `case_id` 与 `task`，材料 `paper.pdf`（双栏）。运行 §2 三步后：

```json
{
  "case_id": "demo",
  "status": "success",
  "assertions": [
    {"id": "a001", "claim": "在 WMT14 上，该模型的 BLEU 为 28.4",
     "subject": "该模型", "relation": "achieves", "object": "28.4 BLEU",
     "evidence": {"quote": "reaches 28.4 BLEU", "seg_id": "p3-s002", "page": 3, "para": 2},
     "provenance": {"source": "https://doi.org/10.xxxx/example"},
     "confidence": "high", "basis": "direct", "status": "verified"}
  ]
}
```

示意输出仅说明接口，不冒充正式案例结果。
