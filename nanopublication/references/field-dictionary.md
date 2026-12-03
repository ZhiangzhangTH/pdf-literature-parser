# 字段字典（field dictionary）

本表定义 `assertions[]` 中每条断言对象的字段、类型、必填性与含义。下游程序可据此直接解析，无需人工清洗。

| 字段 | 类型 | 必填 | 含义 |
|-|-|-|-|
| `id` | string | 是 | 断言唯一标识，形如 `a001` |
| `claim` | string | 是 | 完整陈述句，含条件与限定，可独立判断真假 |
| `subject` | string | 是 | 被断言的主体（模型/方法/数据集/现象） |
| `relation` | string | 是 | 受控关系词（见 relation-vocabulary.md） |
| `object` | string | 是 | 关系的对象或属性值 |
| `evidence.quote` | string | 是 | 原文最小证据片段（逐字） |
| `evidence.seg_id` | string | 是 | 片段所在段落标识，如 `p3-s002` |
| `evidence.page` | int\|null | 是 | 片段页码（无页码填 null） |
| `evidence.para` | int\|null | 是 | 段内序号（无则填 null） |
| `provenance.source` | string | 是 | 论文标识（DOI/URL/arXiv id） |
| `provenance.title` | string | 可选 | 论文标题 |
| `provenance.authors` | string[] | 可选 | 作者列表 |
| `provenance.year` | int\|null | 可选 | 发表年份 |
| `confidence` | enum | 是 | `high`/`medium`/`low` |
| `basis` | enum | 是 | `direct`（直接）/`inferred`（推断） |
| `status` | enum | 是 | `verified`/`pending`/`unresolved` |

## 顶层 result.json 字段

| 字段 | 含义 |
|-|-|
| `case_id` | 输入案例标识 |
| `status` | `success`/`partial`/`failed` |
| `assertions` | 断言数组 |
| `triples` | 由断言派生的 `{s,p,o,assertion_id}` 三元组 |
| `sources` | 段锚点索引（seg_id/page/para/quote 前 160 字） |
| `uncertainty` | 未报告、无法判断、冲突、检查项的汇总 |
| `quality` | 关系词表、检查是否通过、checklist |

## 取值合法性

- `relation` ∈ 受控词表（16 值，见 relation-vocabulary.md）；
- `confidence` ∈ {high, medium, low}；
- `basis` ∈ {direct, inferred}；
- `status` ∈ {verified, pending, unresolved}。

任何越界取值都会在 `finalize` 被记为 issue。
