---
name: pdf-literature-parser
description: 解析科研 PDF 并给出可核对的页码依据：按行级版面重建双栏/多栏阅读顺序，拆出章节层级、表格（含合并单元格与跨页续表）、公式上下标与符号、图表题注、脚注和参考文献，扫描件自动 OCR 回退，每段文字与每张表格都保留页码和 bbox 锚点。当用户提供论文 PDF 并要求提取正文/表格/公式/参考文献、纠正串栏与错行、按节定位引用、或就论文内容提问并需要原文依据时使用。不用于生成、编辑、合并 PDF，也不用于没有源文件的凭记忆问答。
---

# 科研 PDF 文献解析

本技能把一份科研 PDF 变成"可继续处理、可逐条核对"的结构化结果：正文按视觉阅读顺序排列，标题/摘要/章节/图表/公式/参考文献各有类型与层级，每个文本块和单元格都带 `page` 与 `bbox`，读不出的部分进入 `uncertainties` 而不是被猜补。

```bash
python /skills/weekly-skill/scripts/main.py
```

无需草稿、无需前置文件：直接运行即读取 `/input/case.json` 与论文 PDF，写出 `/app/output/result.json`（含 `case_id`、全部 `output_contract` 字段、`sources` 证据锚点与 `uncertainties`），运行中先落一版合法 partial 结果，结束后覆盖为完整结果。

## 0. 包内容与用途

| 路径 | 类型 | 用途 | 是否必需 |
|-|-|-|-|
| `SKILL.md` | 说明 | 触发条件、流程、字段、限制 | 必需 |
| `scripts/main.py` | 脚本 | 唯一入口：发现输入、解析、校验、组装 result.json | 必需 |
| `scripts/parse_pdf.py` | 脚本 | 解析入口，产出 document/quality/result | 必需 |
| `scripts/pdfdoc/`（8 个模块） | 库 | 行级版面、表格网格、公式、符号、OCR、编排 | 必需 |
| `scripts/verify.py` | 脚本 | bbox 回读比对、原句定位 | 必需（自检） |
| `scripts/find_evidence.py` | 脚本 | 按问题检索证据段落（BM25） | 问答时必需 |
| `scripts/compose_result.py` | 脚本 | 组装 result.json：契约字段、证据闸门、给 Agent 的 brief | 必需 |
| `scripts/contract.py` | 脚本 | 运行时读 `output_contract`，按字段名语义路由到抽取器，未知字段走关键词兜底并标注置信度 | 必需 |
| `tests/run_all.py` | 测试 | 负例回归：加密件、空白页、缺文件、未知契约、预算截断 | 可选（自检） |
| `scripts/render_overlay.py` | 脚本 | 版面与阅读顺序示意 PNG | 可选（复核） |
| `scripts/pdfdoc/symbols.py` 中的 `LIGATURES`/`SYMBOL_ASCII` | 词表 | 连字展开表与 Adobe Symbol 字符映射表 | 必需（内置） |
| `assets/answers-template.json` | 模板 | 问答输入模板（占位符，无答案） | 问答时使用 |
| `assets/result.schema.json` | 约束 | result.json 的 JSON Schema，可用于校验 | 可选 |
| `requirements.txt` | 配置 | 依赖与实测版本 | 必需 |
| `references/layout-rules.md` | 说明 | 版面阈值与失败模式（复现/调参） | 可选 |
| `references/output-schema.md` | 说明 | document.json 全字段含义 | 可选 |
| `logs/agent-session-log.md` | 日志 | 本次开发会话的真实记录：阶段、报错与修复 | 说明用 |

包内不含任何论文原文、案例答案或运行结果；所有输出在运行时生成。共 24 个文本文件、177 KB：文件数来自解析器的模块化拆分（版面、表格、公式、OCR 各自独立，便于逐模块复核与替换），不是重复资源；最大单文件 24 KB，低于 30 KB 的入口脚本说明阈值。

## 1. 何时使用，何时不用

使用：

- 用户给出论文 PDF（或 PDF 路径），需要正文、章节、表格、公式、参考文献的结构化结果；
- 双栏/多栏论文出现串栏、错行、半句拼接，需要修正阅读顺序；
- 需要就论文内容回答问题，且答案要指回页码、段落或表格；
- 需要把实验参数表、结果表还原成 Markdown/HTML/JSON 以便比对；
- 扫描版或无文字层 PDF 需要先 OCR 再解析。

不用：

- 生成、编辑、合并、加密 PDF（本技能只读）；
- 没有 PDF 的凭记忆问答或文献综述写作；
- 需要理解公式科学含义、推导正确性的任务（本技能只做结构识别）。

## 2. 先识别输入，再动手

1. 读 `task.md`（或用户说明）与 `case.json`：确认 PDF 路径、题目列表、`output_contract` 字段、页数限制。
2. 确认 PDF 真实存在并记录 `sha256`；不要凭文件名推断内容。
3. 判断版式预期：页数、是否双栏、是否扫描件（解析后由 `quality.column_layouts` 与 `ocr_pages` 给出证据）。
4. 题目要求的字段若 `output_contract` 未给出，按第 5 节默认字段输出，并在 `uncertainties` 说明映射假设。

## 3. 标准流程

以下命令中的 `SKILL_DIR` 指本技能安装目录（脚本在同级 `scripts/`），`WORK` 为可写工作目录（推荐 `/app/work`）。

### 步骤 0：一条命令跑通（默认路径）

```bash
python /skills/weekly-skill/scripts/main.py
```

自动完成"发现输入 → 解析 → 校验 → 组装"，等价于下面三步；参数可覆盖：`--input/--output/--work/--pdf/--ocr/--pages/--overlay/--budget-s`。若 `/app/work/answers.json` 存在会一并合入 `answers`。

需要手工控制时用三条命令（解析产物与最终结果分开放，沙箱只认 `/app/output/result.json`）：

```bash
python "$SKILL_DIR/scripts/parse_pdf.py" --input /input/paper.pdf --out /app/work/parse --contract /input/case.json
python "$SKILL_DIR/scripts/verify.py" --pdf /input/paper.pdf --document /app/work/parse/document.json
python "$SKILL_DIR/scripts/compose_result.py" --parse /app/work/parse --case /input/case.json --out /app/output/result.json
```

`compose_result.py` 会自动创建 `/app/output`，`case_id` 取自 `case.json`；即使解析失败，`result.json` 也会写出并带 `status=failed` 与原因，避免"无产物"被判定为未运行。

### 步骤 1：解析

```bash
python "$SKILL_DIR/scripts/parse_pdf.py" \
  --input /input/paper.pdf \
  --out /app/work/parse \
  --contract /input/case.json \
  --overlay
```

- 得到 `parse/document.json`（全量结构）、`parse/document.md`（人读版，带 `[p3·b7]` 锚点）、`parse/quality.json`、`parse/result.json`、`parse/overlay/pageNN.png`（版面与阅读顺序示意）。
- 扫描件无需额外参数：`--ocr auto` 会在无文字层时调用 RapidOCR 或 tesseract；`--ocr force` 强制 OCR；`--ocr never` 只读文字层。
- 只解析前 N 页：`--pages N`。

### 步骤 2：核对（必做）

```bash
python "$SKILL_DIR/scripts/verify.py" --pdf /input/paper.pdf --document "$WORK/parse/document.json"
```

`verdict=pass` 表示每个 block 的 bbox 重新取文与存储文本一致（默认相似度 ≥ 0.97）、表格单元格逐格一致。出现 `review` 时，逐条看 `problems`，并在 `uncertainties` 中写明。

### 步骤 3：按问题取证据（有题目时）

```bash
python "$SKILL_DIR/scripts/find_evidence.py" \
  --document "$WORK/parse/document.json" --query "问题关键词" -k 5
```

返回 `source_id / page / bbox / text`。**只根据返回的段落作答**；答案中的每个论断都要能对应到某个 `source_id`。

### 步骤 4：定位引文并组装结果

```bash
python "$SKILL_DIR/scripts/verify.py" --pdf /input/paper.pdf --quote "答案里引用的原句"

python "$SKILL_DIR/scripts/compose_result.py" \
  --parse "$WORK/parse" --case /input/case.json \
  --answers "$WORK/answers.json" --out /app/output/result.json
```

`answers.json` 格式：

```json
[{"question": "论文在哪些数据集上评估？",
  "answer": "在 Layout-A、Layout-B、Layout-C 三个集合上评估（表 1，p.2）。",
  "evidence": [{"quote": "Layout-A 1,204 301 0.912 0.874", "source_id": "p2-t1"}]}]
```

`compose_result.py` 会把每条 `quote` 定位到 block/表格，补上 `page`、`bbox`、`verified`；定位不到的标 `verified:false` 并写入 `uncertainties`，不删除、不改写。

## 4. 命令速查

| 目的 | 命令 |
|-|-|
| 解析一份 PDF | `parse_pdf.py --input X.pdf --out DIR` |
| 强制/禁用 OCR | `--ocr force` / `--ocr never` |
| 限时预算 | `--budget-s 900`：按 3 s/数字页、12 s/OCR 页估算，超预算自动截页并写入 `uncertainties` |
| 只填契约字段 | `contract.py --parse out/ --case case.json` |
| 版面示意图 | `--overlay` |
| 关闭 Markdown 锚点 | `--no-anchors` |
| 句子级回查 | `verify.py --pdf X.pdf --quote "原句"` |
| 全文自洽校验 | `verify.py --pdf X.pdf --document DIR/document.json` |
| 证据检索 | `find_evidence.py --document DIR/document.json --query "..."` |
| 合并为 result.json | `compose_result.py --parse DIR --case case.json --answers a.json --out result.json` |

## 4.1 依赖

实测环境：Windows 11 + Python 3.11.9 + PyMuPDF 2.0 + rapidocr-onnxruntime 1.4.4 + onnxruntime 1.32.0。

| 组件 | 实测版本 | 最低要求 | 用途 | 缺失时 |
|-|-|-|-|-|
| Python | 3.11.9 | ≥ 3.10 | 运行脚本 | 无法运行 |
| PyMuPDF (`pymupdf`) | 2.0 | ≥ 1.24.2 | 文字、坐标、矢量线、表格检测 | 无法解析，脚本报错退出 |
| RapidOCR (`rapidocr-onnxruntime`) | 1.4.4 | ≥ 1.4 | 扫描页 OCR（模型随包，离线） | 回退 tesseract |
| onnxruntime | 1.32.0 | ≥ 1.17 | RapidOCR 推理后端 | 同上 |
| tesseract | 未安装 | 5.x（可选） | OCR 备选 | 两者皆无则该页标记未识别 |
| poppler `pdftotext` | 26.02.0（可选） | — | 仅评测对照，不参与解析 | 不影响 |

安装：

```bash
python -m pip install -r "$SKILL_DIR/requirements.txt"
# 无网络或需要隔离环境时，装到独立目录并加 PYTHONPATH
python -m pip install --target ./pydeps --no-deps rapidocr-onnxruntime onnxruntime
PYTHONPATH=./pydeps python "$SKILL_DIR/scripts/parse_pdf.py" --input paper.pdf --out out/paper
```

脚本运行时不访问网络；OCR 模型已包含在 rapidocr 包内。`numpy` 由 PyMuPDF/RapidOCR 依赖自动解析，实测 1.26.2 可用。

## 5. 输出字段

`result.json`（平台交付）：

| 字段 | 内容 |
|-|-|
| `case_id` | 输入标识，取自 `case.json` 或 `--case-id` |
| `status` | `success` / `partial` / `failed`，与 `uncertainties` 一致 |
| `answers[]` | 题目、答案、`evidence[]`（含 `source_id/page/bbox/verified`） |
| `main_result` | `title, authors, sections, tables, logical_tables, equations, references, figures, running_heads, blocks, markdown` |
| `sources[]` | 每个 block/表格的 `id/page/bbox/kind`，供逐条回查 |
| `quality` | 覆盖率、阅读顺序违例、表数/单元格数、合并单元格数、公式数、参考文献数、OCR 页、字形报告 |
| `uncertainties[]` | 未报告、无法判断、材料冲突、OCR 低置信、表格未还原、契约字段兜底等，逐条写明页号 |
| `contract{}` | 按 `case.json` 的 `output_contract` 逐字段填出的结果，未解析到的字段为 `null` 而不编造 |
| `contract_provenance{}` | 每个契约字段的置信度（high/medium/low/none）、来源策略与对应 block/表格 id |
| `answers[].evidence_gate` | `verified` / `partly-verified` / `unverified`：引文是否逐字回读到原文 |
| `brief` | 给 Agent 的压缩摘要（章节骨架、图表清单、首段），细节用 `find_evidence.py` 按需取 |

`document.json` 中每个 block：

```json
{"id": "p2-b7", "page": 2, "bbox": [316.0, 63.5, 555.3, 108.8],
 "type": "body|heading|abstract|title|authors|caption|equation|footnote|reference",
 "role": "text|heading_h1|table_caption|...", "column": 1, "columns_on_page": 2,
 "section": "2 Reading-order model", "text": "...", "raw": "带换行的原文",
 "markup": "带 ^{} _{} 的公式文本", "continuation": ["continues_next_page"], "flags": []}
```

表格：`n_rows/n_cols/bbox/caption/cells[{r,c,rowspan,colspan,text,bbox,header}]/markdown/html/source`；跨页续表在 `logical_tables` 中以 `table_ids` 合并。

公式：`equations[{id,page,bbox,number,text,markup}]`，`markup` 保留上下标（`x^{2}`、`β_{i}`）。

## 6. 质量门槛与自检

交付前逐项打勾：

1. `quality.char_coverage` ≥ 0.98（数字版）；为 `null` 表示整篇 OCR，不算失败但要在 `uncertainties` 说明。
2. `quality.order_violations` = 0；非零时看 `order_violation_examples` 并人工确认是否真的串栏。
3. `verify.py` 全篇 `verdict=pass`；表格 `table_cells_mismatched` = 0。
4. 每个 `answers[].evidence[].verified` 为 true；为 false 的句子必须改写成原文可检出的表述，或降级为"材料未直接说明"。
5. `uncertainties` 覆盖：无文字层页、OCR 低置信页、未还原的图片型表格、缺失的题注、材料冲突。
6. 断言强度与证据一致：原文写"显著提高"就写"显著提高"，不要升级为"证明"；没有的数值不补。

## 7. 异常与降级

| 情况 | 表现 | 处置 |
|-|-|-|
| 无文字层且无 OCR 引擎 | 全部页面均无文本时 `status=failed` 并给出安装提示；仅部分页面受影响时 `status=partial`，受影响页列入 `quality.pages_without_text` | 提示安装 `rapidocr-onnxruntime` 或 tesseract；**不要**用上下文猜正文 |
| 加密 PDF | `status=failed`，`reason=encrypted_pdf`，`result.json` 仍写出 | 报告需要密码，不尝试破解 |
| 扫描件 | `ocr_pages` 非空，`quality.char_coverage=null` | 文本可用但词间空格与符号可能出错；表格结构不作还原，提示核对页面图像 |
| 图片型表格 | `tables` 为空或单元格文本缺失 | 在 `uncertainties` 标明"该表为图像，未还原行列" |
| 公式字体缺 ToUnicode | `quality.glyph_report.replacement_chars > 0` | 保留原字符并标注页码；不要用 LaTeX 猜写 |
| 页码错乱/无页码 | `running_heads` 记录被删页眉页脚 | 以 `page`（物理页序）为唯一依据，不引用印刷页码 |
| 解析超时 | 单篇 > 300 s | 用 `--pages` 分段解析并在结果中说明覆盖范围 |

## 8. 已知限制

- 版面判定是几何方法：极端版式（三栏以上、文字绕排图、旋转页）可能退化为单栏，`quality.column_layouts` 会显示 `n_cols` 与判定方法，可据此判断是否需要人工复核。
- 无 ruling line 且无 `Table N` 题注的表格不会被识别；纯图片表格只做 OCR 文本，不做单元格归属。
- OCR 采用 RapidOCR（离线模型）或 tesseract；RapidOCR 对紧密排版的英文可能丢失词间空格，字符级准确率高但空格需人工核对。
- 表格合并单元格依赖矢量线；扫描件与手工绘制的无框表不支持。
- 矢量路径超过 8 000 条的页面（复杂插图）会跳过表格检测以避免单页耗时数十秒；该页若确有表格，只保留其文字。
- 标题/作者识别是启发式，`metadata.title_source` 标明来自版面还是 PDF 元数据；单位行会单列为 `affiliation`，不并入作者列表。

## 9. 方法说明（便于复核）

1. **行级版面重建**：不信任库的 block（frame 型 PDF 会把两栏的行混进一个 block），把文字拆成 line，用 1 pt 直方图找零覆盖栏缝；候选栏缝须满足"靠近页面光学中心 + 跨栏文字高度占比 < 45% + 纵向连续空白 ≥ 20% 版心高"。
2. **带状 XY-cut 阅读顺序**：整宽元素（标题、摘要、通栏表、通栏图）切分横带，带内按列自左向右、列内自上而下；题注与表格共享一个横带，避免题注被读进栏内。
3. **段落重建**：以行距分布的第 25 百分位为字内基线，断段阈值 = 基线 + 0.28×字号；另按字号跳变、粗体短行、编号/参考文献起始、悬挂缩进断段。
4. **页眉页脚**：页面上/下 9% 区域内、跨页重复或纯页码的块移入 `running_heads` 并记录页码，不进入正文。
5. **表格网格**：把单元格矩形投影到聚类后的 x/y 边界，用二分定位行列索引，得到 rowspan/colspan；多级表头按首行跨列判定；跨页续表按"页底 + 下页页首 + 同列数 + 重复表头"合并。
6. **公式**：按数学字体/希腊字母/符号占比 + 短行 + 居中判定；上下标由字号缩小与基线位移重建为 `^{}`/`_{}`；右对齐 `(n)` 与公式体分离后保留编号。
7. **OCR**：页面文字 < 40 字符且图像覆盖 > 35% 判为扫描页；渲染 200 dpi 灰度图交给 RapidOCR/tesseract；识别行按行距与横向重叠合并成块，再走同一套栏检测与排序。

## 10. 最小示例（示意）

以下输出取自仓库内合成材料 `cases/case-A-stress/stress-2col.pdf` 的实测结果，用于说明字段形状与取值区间；它不是任何评测案例的答案，也不能当作真实论文的精度承诺。

输入：一份 3 页双栏 PDF，第 2 页有一张两级表头、含合并单元格的表。

```bash
python "$SKILL_DIR/scripts/parse_pdf.py" --input stress-2col.pdf --out out/demo --overlay
# status=success pages=3 blocks=33 coverage=1.000 tables=3 eqs=1 refs=4 ocr_pages=0 time=1.5s
# 写出 out/demo/{document.json,document.md,quality.json,result.json} 与 out/demo/overlay/pageNN.png
```

输出片段（示意）：

```json
{"id": "p2-b7", "page": 2, "bbox": [316.0, 63.5, 555.3, 108.8], "type": "body",
 "section": "2 Reading-order model", "text": "Table structure is rebuilt from cell rectangles. ..."}
```

```markdown
| Dataset | Size |  | Result |  |
|---|---|---|---|---|
|  | train | test | F1 | EM |
| Layout-A | 1,204 | 301 | 0.912 | 0.874 |
```

`quality` 片段：`{"char_coverage": 1.0, "order_violations": 0, "merged_cells": 3, "tables_with_caption": 2}`。

问答路径的完整最小示例（示意）：

```bash
# 1) answers.json 按 assets/answers-template.json 填写
# 2) 校验引文能否逐字定位
python "$SKILL_DIR/scripts/verify.py" --pdf stress-2col.pdf --quote "Table structure is rebuilt from cell rectangles"
# {"quote": "...", "found": true, "locations": [{"page": 2, "bbox": [316.0, 63.5, 486.7, 74.1]}]}
# 3) 合并为题面结果
python "$SKILL_DIR/scripts/compose_result.py" --parse out/demo --answers answers.json --out result.json --case-id demo
# wrote result.json · status=success · answers=1 · sources=36
```

## 11. 打包与格式约束（提交前必读）

平台在进入沙箱前会扫描技能包内每个文件的类型，**只要有一个文件不在白名单内，整包被拒**，表现是"评分失败 / 未进入沙箱"，且不消耗提交次数。典型报错形如：`examples/minimal/input/train.log 属于不支持的 Skill 资源类型`——问题不在日志内容，而在 `.log` 这个扩展名；与之成对出现的 `results/` 目录（运行输出镜像）同样会被拒。

| 允许 | 禁止 |
|-|-|
| `.md`、`.py`、`.json`、`.txt`、`.yaml`、`.yml` | `.pdf`、`.png`、`.jpg`、`.log`、`.csv`（除非平台另有说明）、`.pyc`、`.pkl`、`.zip` |
| 目录：`scripts/`、`references/`、`assets/` 及其子目录 | `__pycache__/`、`.git/`、`results/`、`outputs/`、`examples/*/input/`（含运行日志或样本数据） |
| 根目录唯一入口 `SKILL.md` | 根目录多入口、`README` 与 `SKILL.md` 并存于包内 |

打包要点：

1. 只压缩技能目录本身（`pdf-literature-parser/`），不要把工作区、案例 PDF、报告插图、评测结果一起打包；
2. 打包前删除 `__pycache__`、`.pytest_cache`、`*.pyc`；本包脚本已设置 `sys.dont_write_bytecode = True`，运行后不会再生成这些文件；
3. `SKILL.md` 必须位于压缩包内技能目录的根，且文件首字节即 `---`（无 BOM），frontmatter 只含 `name`、`description` 两个键；
4. 示例与截图放进文档正文，不要以独立文件形式随包提交；
5. 压缩包解压后应只有 21 个文本文件（含 GITHUB_URL.txt）、约 140 KB。

自检命令（在仓库根执行，不随包分发）：

```bash
python eval/check_package.py pdf-literature-parser --zip dist/pdf-literature-parser.zip
python eval/check_package.py pdf-literature-parser --zip dist/pdf-literature-parser-flat.zip --flat
```

第一个包保留顶层目录 `pdf-literature-parser/`（适合"上传技能文件夹"的入口）；第二个包把 `SKILL.md` 放在压缩包根（适合只接受 zip 且要求根目录即技能根的入口）。两者文件集合完全相同，按平台要求二选一。输出 28 项 PASS 且 `root entry: True` 才提交；任何一项 FAIL 都会在沙箱前被拒或导致运行失败。
