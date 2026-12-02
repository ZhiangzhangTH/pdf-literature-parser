# 开发会话日志（节选）

本文件按发生顺序记录本次开发的真实操作与结果，供评审核对"实现是否经过实测"。原始对话逐字记录由平台保存；此处按阶段摘录命令与输出，未发生的事项不写入。时间戳未记录，条目顺序即发生顺序。

## 阶段 0：环境与赛题

| 动作 | 结果 | 证据 |
|-|-|-|
| `curl https://play.bohrium.com/api/challenges/product-arena-08-3027d350` | 返回空（本机 curl 不可用，退出码 000） | — |
| 改用 `web_fetch` 取同一 URL | 取到赛题 JSON 与页面正文 | `web/` 下的抓取副本 |
| 记录评分口径 | 实际效果 40（完成度 15、正确性 15、完整性 5、可核验性 5）、使用增益 25、创新增益 15、可靠体验 10、生态贡献 10、公开 GitHub +5 | 赛题页正文 |
| 环境探测 | Python 3.11.9、PyMuPDF 2.0、numpy 1.26.2 可用；无 pdfplumber、无 tesseract；`pip install` 到 site-packages 报 WinError 5 | 终端输出 |

## 阶段 1：调研现有 PDF 技能

| 动作 | 结果 |
|-|-|
| 抓取 `anthropics/skills` 的 `pdf` SKILL.md | 以 `pypdf`/`pdfplumber` 的 `extract_text`、`extract_tables` 为主，按库默认顺序拼接 |
| 抓取同仓库 issue #1078 | 指出 `pdftotext -layout` 在多页位置型表格上按页重算列宽，跨页列漂移 |
| 结论 | 增量应放在行级栏模型、合并单元格网格、公式上下标、bbox 锚点与自洽校验，而非再包一层库调用 |

## 阶段 2：解析器实现

按模块实现 `scripts/pdfdoc/`：

1. `extract.py`：把页面拆成 span/line/block，记录字号、粗体、字体名与 bbox。
2. `layout.py`：栏缝检测与带状 XY-cut（行级，不信任库的 block）。
3. `structure.py`：标题/作者/单位、章节层级、题注、公式、参考文献。
4. `tables.py`：表格网格重建（rowspan/colspan）、跨页续表合并。
5. `symbols.py`：连字展开、Adobe Symbol 重映射、行拼接与连字符处理。
6. `ocr.py`：扫描页判定与 RapidOCR/tesseract 回退。
7. `pipeline.py`：编排、质量指标、`document.json`、Markdown 渲染。
8. 命令行：`parse_pdf.py`、`verify.py`、`find_evidence.py`、`compose_result.py`、`render_overlay.py`。

## 阶段 3：合成受控案例并修复缺陷

生成 `eval/tools/make_stress_case.py`（3 页、612×792、双栏、逐行跨栏写入、页眉页脚、通栏表 1、跨页表 2、公式 `E = αx² + βᵢ (1)`、脚注、4 条参考文献、逐段逐格真值）。

开发中实际遇到并修复的问题：

| 现象 | 原因 | 修复 |
|-|-|-|
| 块内左右栏行交错 | 生产者按行写内容流，库的 block 已混合 | 改为行级重建，全流程以 line 为单位 |
| 栏缝落在 185 而非 306 | 单位行横跨两栏，使空白直方图偏移 | 取最小覆盖带，并加入光学中心约束 |
| 扫描第 3 页误判双栏 | 单元格碎片造成伪栏缝 | 增加跨栏高度比 ≤ 0.45、纵向连续空白 ≥ 0.20、偏离页心 ≤ 0.12×页宽 |
| 所有单元格都被判为 rs2 cs2 | 边界分箱 off-by-one | 改用 `bisect_right` 与 ±1.5 pt 内缩 |
| 表头 `Dataset` 跨到第二列 | 竖线只在表体绘制 | 生成器改为整列贯通绘制（案例侧修正） |
| `∗`、`·` 变空白或错误码位 | Times 字体缺该字形 | 案例改用 `*`、`-`；解析器记录替换字符数 |
| `'tuple' object has no attribute 'x0'` | PyMuPDF 2.0 的 `TableRow.cells` 返回元组 | 增加 `_as_rect` 归一化 |
| ACL 题名/作者漏检 | 正文字号 11，标题阈值 14.85 高于实际 14.3 | 改为"首页最大字号"判定，单位行单列 `affiliation` |
| OCR 临时文件无法删除 | Windows 文件占用 | `mkstemp` + 关闭句柄 + 忽略 OSError |
| LoRA 单页耗时 45 s | 该页 4.6 万条矢量路径，逐页调用表格模型 | 图元数 > 8000 的页面跳过表格检测（26 页 185 s → 19–66 s） |
| 表格单元格回退取文慢 | 空格子也调用 `get_textbox` | 有行数据时只用行选择，不再回退 |

## 阶段 4：真实论文与扫描件

| 动作 | 结果 |
|-|-|
| 解析 ACL 2020（6 页，双栏） | 130 块、3 表、28 条参考文献，覆盖率 1.000，2–8 s |
| 解析 YOLOv4（17 页） | 390 块、8 表、2 公式、62 条参考文献，覆盖率 1.000 |
| 解析 LoRA（26 页） | 468 块、14 表、33 公式、62 条参考文献，覆盖率 1.000 |
| 渲染扫描件（150 dpi、JPEG q65） | 3 页、53 块、OCR 置信度 0.970/0.983/0.975，逐段相似度均值 0.939 |
| 加密 PDF 测试（本次核对新增） | `status=failed`、`reason=encrypted_pdf`，仍写出 `result.json` |
| 无 OCR 引擎测试（本次核对新增） | `status=failed`、`pages_without_text=[1,2,3]`，提示安装 rapidocr/tesseract |

## 阶段 5：评测

| 动作 | 结果 |
|-|-|
| 写 `eval/score.py` | 序列 F1、整句回收、段落完整率、5-gram 回收、页眉残留、单元格准确率 |
| 与三种基线对比（同一 PDF） | Skill 0.990 / 1.000 / 1.000 / 0.994；`pdftotext -raw`、`-layout`、PyMuPDF 均为 0.631 / 0.618 / 0.500 / 0.77–0.79 |
| `verify.py` 全篇自洽校验 | 案例 A：32 块 + 1 公式，相似度 1.000，46/46 单元格，`verdict=pass` |
| 出图 | `eval/make_figures.py` → `report/figures/fig1_layout_page2.png`、`fig2_order_metrics.png` |

## 阶段 6：提交前逐项核对（本次）

| 核对项 | 动作 | 结果 |
|-|-|-|
| YAML 元信息 | `yaml.safe_load` 解析 frontmatter | 仅 `name`、`description` 两个键，解析通过 |
| 资源与依赖 | 补 `requirements.txt`、`assets/answers-template.json`、`assets/result.schema.json`，依赖表写入实测版本 | 已写入 |
| 失败处理文档与实现一致 | 实测加密 PDF 与无 OCR 两条路径 | 发现文档写 `partial`、实现为 `failed`，已改正文档 |
| 最小示例 | 补问答路径的完整命令链，并标明输出取自合成材料 | 已写入 |
| 提交内容 | 检查 Skill 目录不含 PDF、答案与运行结果 | 目录仅含 19 个文本文件 |

## 阶段 7：按赛题原文复核并借鉴公开经验包

| 动作 | 结果 |
|-|-|
| 重读赛题页与 runtime contract | 明确 `Create /app/submission/SKILL.md`、`/app/output/result.json`、50 文件/500 KB/2 MB、无符号链接等约束；另有一句 `Resource entry point: environment/resources.yaml`，未给出 schema |
| 检索 GitHub 上本题的开源作品 | 未找到 `product-arena-08`（文献文档解析）的公开实现或高分 Skill；同系列参赛者的竞赛技巧存放于私有仓库 |
| 找到并阅读公开方法论包 | `Richard-He-happy/sci-agent` 的 `sci-skill-design`、`sci-deliverable-package-ops`（交付包核验基准）、`sci-literature-reading` |
| 提取硬门槛 | 单根布局、根下 SKILL.md、frontmatter 合法且 description 单行、静态资源白名单、无符号链接、首个代码块为唯一绝对路径入口命令、无占位 URL、无缓存文件 |
| 对照自查 | 发现三处不符：首个代码块是三条相对路径命令、缺单一入口脚本、无 early partial 产物 |
| 改造 | 新增 `scripts/main.py`（默认 /input → /app/output，先写 partial 再覆盖，异常一律退出码 0）；SKILL.md 首个代码块改为 `python /skills/weekly-skill/scripts/main.py`；`eval/check_package.py` 扩到 28 项 |
| 回归 | 单入口在案例 A（3 页，3.3 s）、ACL（130 块，4.7 s）、扫描件（53 块）上均 status=success；空输入与加密 PDF 均写出 failed 结果且退出码 0 |
| 包体 | 20 个文本文件、139 KB，两个 zip（顶层目录 / flat）各 54 KB，28 项检查全 PASS |

## 阶段 8：发布到 GitHub 并核验

| 动作 | 结果 |
|-|-|
| 沙箱内测试 git 传输 | 默认 schannel 报 `SEC_E_NO_CREDENTIALS`；改用 `http.sslBackend=openssl` 后 `ls-remote` 成功 |
| 尝试代为推送 | 失败：credential.helper=manager 需拉起 `sh.exe`，沙箱禁止命名管道；用户改在本地推送 |
| 本地建仓 | `bohrium/repo`：38 个受控文件、2 次提交、main 分支，`.gitignore` 排除 pydeps/dist/PDF/日志 |
| 用户推送 | 成功：仓库 public、默认分支 main、38 个 blob、`SKILL.md` 可匿名读取（12 259 字符） |
| 核验缺项 | `GITHUB_URL.txt` 在仓库根与提交包根均 404，题面要求的链接文件尚未提交 |
| 补齐 | 写入两份 `GITHUB_URL.txt`（无 BOM），本地提交 `793fdc6`；提交包文件数 20 → 21，两个 zip 重打（54.6 / 53.7 KB） |
