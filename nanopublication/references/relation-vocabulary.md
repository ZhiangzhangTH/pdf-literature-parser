# 关系受控词表（relation vocabulary）

16 个值，小写。方向约定为「主语 关系 对象」三元组的 RDF 语义：`subject relation object`。

| 关系 | 语义 | 示例 |
|-|-|-|
| `proposes` | 提出（方法/模型/假设） | 本文 proposes 一种新编码器 |
| `uses` | 使用（数据/工具/方法） | 该模型 uses BERT 作为编码器 |
| `improves` | 改进（相对基准） | 该方法 improves BLEU 2.1 分 |
| `evaluates` | 评测（在数据集/任务上） | 实验 evaluates 该模型于 WMT14 |
| `achieves` | 达到（数值结果） | 模型 achieves 28.4 BLEU |
| `compares` | 对比（方法间比较） | 研究 compares A 与 B |
| `applies` | 应用（方法用于场景） | 本文 applies 该方法到医学文本 |
| `validates` | 验证（假设/结论） | 结果 validates 原假设 |
| `extends` | 扩展（已有工作） | 本工作 extends Merkx 等人的框架 |
| `belongs_to` | 属于（类属） | 该方法 belongs_to 自监督学习 |
| `has_property` | 具有属性 | 该数据集 has_property 双语平行 |
| `causes` | 导致（因果） | 噪声 causes 性能下降 |
| `indicates` | 表明（证据指向） | 结果 indicates 该因素重要 |
| `associated_with` | 相关（弱关联，非因果） | A associated_with B |
| `measured_by` | 由…度量 | 质量 measured_by BLEU |
| `derived_from` | 派生自 | 该表示 derived_from 语音输入 |

## 判定要点

- 因果用 `causes`，非因果相关用 `associated_with`，两者不可混用。
- `achieves` 只接数值结果；`evaluates` 只接评测对象/数据集。
- 关系方向写反（如"数据集 uses 模型"）会在 `finalize` 被记为可疑；起草时先确认"谁作用于谁"。
- 词表未覆盖且确有必要的，可在 `claim` 内用自然语言说明，并在 `uncertainty` 记录"关系词表外"，不要新造未登记的 relation 值。
