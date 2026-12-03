# 字段字典（field dictionary）

## entities[]（实体）

| 字段 | 类型 | 必填 | 含义 |
|-|-|-|-|
| `id` | string | 是 | 唯一标识，如 `e01` |
| `name` | string | 是 | 实体名称（缩写或全称） |
| `type` | enum | 是 | 见下方词表 |
| `canonical` | string | 可选 | 规范名（用于消歧） |
| `evidence.quote` | string | 是 | 原文最小证据片段（逐字） |
| `evidence.seg_id` | string | 是 | 片段所在段，如 `p2-s003` |
| `evidence.page` | int\|null | 是 | 页码（无页码填 null） |
| `evidence.para` | int\|null | 是 | 段内序号 |

## relations[]（关系）

| 字段 | 类型 | 必填 | 含义 |
|-|-|-|-|
| `id` | string | 是 | 唯一标识，如 `r01` |
| `head` | string | 是 | 头实体 id（必须已登记） |
| `relation` | enum | 是 | 见 relation-vocabulary.md |
| `tail` | string | 是 | 尾实体 id（必须已登记） |
| `evidence.quote` | string | 是 | 原文最小证据片段 |
| `evidence.seg_id` | string | 是 | 片段所在段 |
| `evidence.page` | int\|null | 是 | 页码 |
| `evidence.para` | int\|null | 是 | 段内序号 |
| `confidence` | enum | 可选 | `high`/`medium`/`low` |

## 顶层 result.json

| 字段 | 含义 |
|-|-|
| `case_id` | 输入案例标识 |
| `status` | `success`/`partial`/`failed` |
| `entities` / `relations` | 实体表 / 关系表 |
| `triples` | 由关系派生的 `{s,p,o,relation_id}` |
| `graph` | `{nodes, edges, n_nodes, n_edges}` 图结构 |
| `sources` | 段锚点索引 |
| `uncertainty` | 未报告、无法判断、冲突、检查项汇总 |
| `quality` | 词表、检查是否通过、checklist |

## entity.type 词表

`paper, author, institution, object, algorithm, model, dataset, metric, conclusion, method, task`
