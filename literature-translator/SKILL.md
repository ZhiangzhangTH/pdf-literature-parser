---
name: literature-translator
description: 科研文献双语对照翻译 Skill：把论文按语义段落切分并携带页码锚点，抽取领域术语生成可锁定的术语表，逐段翻译产出原文-译文段落级对齐，翻译后自动核验段落完整性、术语一致性、数字/单位/公式/引用编号保留情况，并输出待人工确认清单；扫码件缺失、公式为图片、参考文献无法解析时明确降级而不是含混处理。
---

# 科研文献双语对照翻译

本技能把一篇科研论文翻译成**可复核的双语对照结果**：原文按语义段落切分并带页码/段落锚点，术语表驱动译名统一，逐段译文与原文段落级对齐，翻译后自动核验"术语稳、段落全、关系准、可核验"四件事。核心闭环是：**抽取 → 术语锁定 → 逐段翻译 → 自检 → 双语对照输出**。

## 0. 包内容与用途

| 路径 | 用途 |
|-|-|
| `scripts/main.py` | 唯一入口：发现输入 → 切分段落 → 抽取术语 → 写模板 →（翻译后）核验 → 组装 result.json |
| `scripts/pipeline.py` | 库函数：段落切分、术语抽取、双语模板、译文核验、结果组装 |
| `assets/glossary-template.json` | 术语表格式（占位，无答案） |
| `references/translation-rules.md` | 术语、段落、数字公式引用的翻译规则与失败模式 |
| `requirements.txt` | 依赖（PyMuPDF） |
| `tests/run_all.py` | 负例回归：漏段、术语不一致、数字丢失、空输入 |
| `GITHUB_URL.txt` | 公开链接（第一行） |

## 1. 何时使用，何时不用

**使用**：需要把一篇科研论文（或明确段落区间）翻译成中英双语对照、且要求术语统一、每段能指回原文、数字公式引用不丢的场景。

**不使用**：只要求大意或摘要改写（无需逐段对照）；目标语言不是中文；材料是纯扫描件且不允许 OCR。

## 2. 先识别输入，再动手

`/input/` 下通常有：

- `case.json`：任务说明与 `output_contract`（字段名因案例而异，运行时会按语义路由填充）；
- `task.md`：翻译指令（目标语言、范围、术语偏好）；
- 论文材料：PDF 或纯文本/JSON（已分段）。

先读 `case.json` 确认材料路径、翻译范围（全文 / 某页某段区间）与 `output_contract`，再读 `task.md` 的术语偏好；**不要根据文件名臆测内容**。

## 3. 标准流程（Agent 视角）

### 步骤 0：一条命令跑通（默认路径）

```bash
python /skills/weekly-skill/scripts/main.py
```

等价三步：

```bash
# 1. 抽取段落 + 术语，写出双语模板与部分结果
python scripts/main.py --input /input --output /app/output --work /app/work

# 2. 按模板逐段翻译（见下），把译文写入 /app/work/translation.json

# 3. 核验并生成最终 result.json
python scripts/main.py --input /input --output /app/output --work /app/work --finalize
```

### 步骤 1：抽取阶段（脚本自动）

`pipeline.py` 会产出：

- `work/segments.json`：`[{seg_id, page, para, src, section}]`，段落边界按语义切分，跨页/跨栏合并为同一段，段号与原文一一对应；
- `work/glossary.json`：候选术语表 `[{term, suggestion, status: pending|locked, occurrences}]`；
- `work/template.json`：双语模板，每个 `seg_id` 对应 `{src, tgt: "", term_hits: []}`。

此时 `result.json` 已先落一版 `status=partial`，避免超时无产物。

### 步骤 2：逐段翻译（Agent 做，规则如下）

1. **逐段翻，不合并、不跳段、不重排**：`template.json` 有几个段，译文就必须有同数的段；
2. **术语锁定**：先确认 `glossary.json` 里 `pending` 术语的译名，翻正文时同词同译；标题、摘要、正文、图注、结论里同一术语必须一致；
3. **数字/单位/公式/引用原样保留**：`1e-3`、`mA`、`Eq. (3)`、`[12]`、`Fig. 2a` 不翻译、不改写、不丢；
4. **译不准就标**：拿不准的术语或句子，译文后加 `〔译法待核：<术语>〕`，并写进 `work/uncertain.json`；
5. 把译文写入 `work/translation.json`：`{"segments": [{"seg_id": "...", "tgt": "..."}]}`。

### 步骤 3：核验与成稿（`--finalize`）

`verify_translation.py` 的检查会跑一遍：

- **段落全**：每个 `seg_id` 都有非空译文，无重复、无错位；
- **术语稳**：锁定术语在全文译文中译名一致，不一致处列出；
- **关系准**：源文里的数字、单位、公式编号、`[n]` 引用、图表编号是否都在译文里原样出现；
- **可核验**：每段译文带 `page/para` 锚点，术语带 `occurrences` 定位。

结果写进 `result.json`（含 `case_id`、全部 `output_contract` 字段、`sources`、`uncertainties`、`checklist`），并把"需人工确认清单"单独列在 `checklist` 里。

## 4. 命令速查

| 动作 | 命令 |
|-|-|
| 抽取 + 模板 + partial | `main.py --input /input --output /app/output --work /app/work` |
| 核验 + 最终结果 | `main.py ... --finalize` |
| 只做术语抽取 | `python pipeline.py extract-terms --input paper.pdf --out glossary.json` |
| 只做译文核验 | `python pipeline.py verify --work /app/work` |
| 强制 OCR 扫描件 | `main.py ... --ocr force` |
| 指定页范围 | `main.py ... --pages 2-6` |

## 5. 输出字段

`result.json` 顶层：

| 字段 | 含义 |
|-|-|
| `case_id` | 案例标识 |
| `status` | `success` / `partial` / `failed` |
| `translation` | 双语对照：`[{seg_id, page, para, src, tgt, term_hits}]` |
| `glossary` | 术语表（含锁定状态与出现位置） |
| `checklist` | 待人工确认清单 |
| `sources` | 每个段落的页码/段落锚点 |
| `uncertainties` | 未译、不确定、冲突、OCR 低置信等，逐条写页号 |
| `runtime_seconds` | 运行时长 |

## 6. 质量门槛与自检

1. 段落数：`translation` 长度 == `segments` 长度，无空译文（除明确标注"本节不译"的段）；
2. 术语一致率：锁定术语在全部译文中译名唯一；
3. 数字保留率：源文中的数字串在译文中一一出现；
4. 未译/不确定项都在 `checklist` 或 `uncertainties` 里，不静默。

## 7. 异常与降级

| 情形 | 处置 |
|-|-|
| 无文字层（扫描件） | `--ocr auto` 调 OCR；失败则 `status=partial` 并标明哪些页未识别 |
| 公式/表格为图片 | 不编造；译文标 `〔此处为图片型公式，需人工核〕`，写进 checklist |
| 参考文献无法解析 | 保留原始条目编号，标记"未解析" |
| 语言混杂 | 只翻指定目标语言部分，其余保留并在 uncertainties 说明 |
| 输入残缺 | `status=partial`，明确残缺位置 |

## 8. 已知限制

- 本技能做**结构、术语与核验**，译文本身由调用方 Agent（LLM）生成；翻译质量受模型影响；
- 术语表为候选抽取 + 建议译名，首次需人工确认后才 `locked`；
- 不处理排版级还原（图文混排出版级版式不在范围）。

## 9. 最小调用示例（示意）

```
# 输入：/input/case.json 指定 paper.pdf，范围全文，目标语言中文
python scripts/main.py --input /input --output /app/output --work /app/work
# → 产出 segments.json(18 段) / glossary.json(34 术语) / template.json / result.json(status=partial)
# Agent 按 template 翻译后写 translation.json
python scripts/main.py --input /input --output /app/output --work /app/work --finalize
# 示意输出（非正式案例）：
# wrote result.json · status=success · segments=18 · glossary=34 · checklist=3
# verify: 段落全=18/18 · 术语一致=31/34 · 数字保留=47/47
```

## 10. 打包与格式约束

只含 UTF-8 文本：`.md/.py/.json/.txt`。无 PDF、无 `.log`、无 `__pycache__`、无 `results/` 目录、无符号链接；`SKILL.md` 首字节为 `---`，`description` 单行；`GITHUB_URL.txt` 第一行写公开链接。文件数 ≤ 50、单文件 ≤ 500 KB、总计 ≤ 2 MB。
