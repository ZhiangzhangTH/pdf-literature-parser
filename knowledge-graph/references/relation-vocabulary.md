# 关系受控词表（relation vocabulary）

12 个值，小写。方向约定 `head relation tail`（RDF 三元组语义）。

| 关系 | 语义 | 示例 |
|-|-|-|
| `proposes` | 提出（方法/模型/假设） | 本文 proposes 一种编码器 |
| `uses` | 使用（数据/工具/方法） | 模型 uses BERT |
| `improves` | 改进（相对基准） | 该方法 improves 基线 |
| `applies` | 应用（方法用于场景） | 本文 applies 该方法到医学 |
| `validates` | 验证（假设/结论） | 实验 validates 假设 |
| `cites` | 引用（文献） | 本文 cites Merkx 等 |
| `affiliated_with` | 隶属（作者-机构） | 作者 affiliated_with 某大学 |
| `belongs_to` | 属于（类属） | 该方法 belongs_to 自监督 |
| `evaluates` | 评测（模型-数据集） | 实验 evaluates 模型于 WMT14 |
| `achieves` | 达到（模型-数值） | 模型 achieves 28.4 BLEU |
| `part_of` | 是…的组成部分 | 编码器 part_of 模型 |
| `compares` | 对比（方法间） | 研究 compares A 与 B |

## 判定要点

- 作者与机构用 `affiliated_with`，论文与作者用 `part_of`/`cites` 视语义而定；
- `cites` 只用于文献间引用关系，不用于方法使用（方法用 `uses`）；
- `achieves` 接数值，`evaluates` 接评测对象；
- 头尾实体 id 必须已登记，方向写反会被 finalize 记为可疑；
- 词表外确有必要的关系，在 `claim`/`uncertainty` 说明，不新造未登记的 relation 值。
