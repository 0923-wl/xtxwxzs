# METHOD — 使用与方法说明

## 用途与适用条件

在一批科研文件上做批量整理：盘点、归档分类、元数据、标签、规范命名、去重、版本关系维护、目录索引修复、库内检索问答。适用条件：

- 目标是一个文件目录（本地文件系统），规模从几十到数千文件；
- 材料是常见科研资料形态：PDF（含扫描件/损坏件）、Office 文档、图片、CSV/TSV 数据表、文本目录表；
- 案例提供 `case.json`（含输出契约）与 `task.md`；目录/索引/别名说明可选，提供则自动纳入对账与版本证据。

不适用：单篇文献精读、全文翻译、写作润色、文献检索发现（找库外新文献）、付费墙出版商后台操作、私有 Zotero 库同步。

## 调用方式

```bash
SKILL_ROOT=<SKILL.md 所在目录>
IN=<材料根目录>          # case 指定为准
WORK=/app/work
OUT=/app/output

python3 "$SKILL_ROOT/scripts/inventory.py"    --input "$IN" --work "$WORK" --out "$OUT"
python3 "$SKILL_ROOT/scripts/extract_meta.py" --work "$WORK" --out "$OUT" --case "$CASE"
python3 "$SKILL_ROOT/scripts/alias_match.py"  --work "$WORK" --out "$OUT" --case "$CASE"
python3 "$SKILL_ROOT/scripts/version_link.py" --work "$WORK" --out "$OUT" --case "$CASE"
python3 "$SKILL_ROOT/scripts/organize.py"     --work "$WORK" --out "$OUT" --case "$CASE" --skill-root "$SKILL_ROOT"
python3 "$SKILL_ROOT/scripts/repair_index.py" --work "$WORK" --out "$OUT" --case "$CASE"
python3 "$SKILL_ROOT/scripts/answer_queries.py" --work "$WORK" --out "$OUT" --case "$CASE" --task-md "$TASK_MD"
python3 "$SKILL_ROOT/scripts/build_manifest.py" --work "$WORK" --out "$OUT" --case "$CASE"
python3 "$SKILL_ROOT/scripts/make_result.py"  --case "$CASE" --out "$OUT" --work "$WORK"
python3 "$SKILL_ROOT/scripts/verify.py"       --case "$CASE" --out "$OUT"
```

`repair_index.py` / `answer_queries.py` 在案例没有目录或问题时自动跳过并记录原因。`verify.py` 返回非零表示有检查未过，修复后重跑对应阶段再验。

## 输入输出

| 路径 | 内容 |
|---|---|
| `/input/case.json` | 案例定义：任务、材料位置、输出契约（字段清单）、问题列表（如有） |
| `/input/task.md` | 任务说明；编号问句会被问答阶段采集 |
| `/app/work/run_log.md` | 运行记录（append-only，一行一事实） |
| `/app/output/result.json` | 交付结果：契约字段 + `case_id` + `status`/`sources`/`uncertainty`/`changes` |
| `/app/output/library/` | 组织后的资料库（见目录规范） |
| `/app/output/00_catalog/` | `inventory.json` `meta.json` `alias_map.json` `version_graph.json` `placement.json` `operations.jsonl` `final_manifest.json` `manifest.tsv` `answers.json` `index_repair.json` `catalog_repaired.csv` `verification_report.json` |
| `/app/work/llm_decisions.json` | 模型对歧义条目的判断记录（有才写） |

### result.json 字段映射

字段名取自案例输出契约。映射规则（子串匹配，见 `scripts/make_result.py` 的 `PATTERNS`）：

| 契约字段名片段 | 取值来源 |
|---|---|
| case_id / status / outcome | 案例 ID / 运行状态（success、partial、failed） |
| files / inventory / 清单 | 文件条目简表（原路径、库内路径、哈希、类型、处置、角色、标题、年份、DOI） |
| metadata / 元数据 | 逐文件逐字段 `{value, source, confidence, missing_reason}` |
| tag / label / 标签 | 逐文件标签数组（含证据摘录） |
| version / dedup / duplicate / 版本 / 去重 | 版本族、canonical 决策、重复对 |
| operation / log / change / journal / 日志 | 操作日志指针与条目数、回滚方式 |
| fail / error / skip / conflict / recovery / 失败 / 冲突 | 失败/跳过/冲突条目与恢复建议 |
| answer / question / search / 检索 / 问答 | 问答结果（含证据） |
| index / catalog / repair / 索引 | 目录对账结果与修复后索引 |
| coverage / summary / note / source / uncertainty / hash / permission | 相应清单区块 |

认不出的字段名不省略：填运行摘要并在 `contract_notes.unmapped_fields` 列出。

## 关键方法

1. **哈希与指纹**：sha256 逐文件计算，重复判定先比 sha256；版本族聚类用 DOI（归一）→ arXiv ID（去版本号）→ 归一标题+第一作者+年份（相差≤1）→ 标题相似度 ≥0.92（限同作者）。
2. **文本提取级联**：`PDF_TEXT_TOOL` 环境变量 → `pdftotext` → `pypdf` → `pdfminer.six` → 内置 zlib 流解析（纯标准库）。实际用到的解析器记入 `meta.json`。DOCX 走 zip+XML 去标签。
3. **标题/作者启发式**：标题取首页非页眉首段，支持换行标题合并（连接词结尾强制续行）；作者从标题后窗口提取，兼容逗号分隔与空格分隔（BERT/GPT-3 式）命名，脚注符号剥离，机构/邮箱行截断。所有启发式产出 `confidence` 标注。
4. **目录对账**：目录文件（catalog/index/清单/别名/README/CSV 表）解析出条目（支持 JSON、CSV/TSV、Markdown 表、`X（又称 Y）` 行式），与实际文件按 DOI/标题归一/别名/文件名对齐，输出 matched / entry_without_file / file_without_entry / ambiguous 四态。
5. **命名**：`{year}_{author}_{slug}.{ext}`；slug ASCII 折叠、小写连字符、48 字符词边界截断；CJK 折叠后过短改用 `t`+标题 MD5 前 8 位；非法字符替换；冲突加 `__2` 递增，永不覆盖。

## 目录规范

见 `rules/taxonomy.md`。骨架：`library/`（`00_catalog/` `reference/` `literature/<type>/<year>/` `supplements/<family_id>/` `datasets/<slug>/` `scans/<year>/` `_archive/{duplicates,superseded}/` `_review/{conflicts,unclassified,no_text_layer}/`）。判定顺序：管理性文件 → 不可解析 → 补充材料 → 数据集 → 扫描件 → 预印本 → 学位论文 → 会议 → 图书 → 报告 → 期刊 → other。跨主题用标签表达，目录只放单一主类型，次类型记 `secondary_types`。

## 版本与去重政策

见 `rules/versions.md`。要点：版本全保留；canonical 决策序列 `published > accepted_manuscript > revision > preprint > unknown`，同角色内按“取代说明 → arXiv 版本号 → mtime → 文件名”排序；同哈希/同文本指纹副本不进正册，留档 `_archive/duplicates/` 并记 `duplicate_of`/`near_duplicate_of`；行政性版本说明与内容证据冲突时并存记录、标注待裁决。

## 限制

- 标题/作者启发式对极端排版（多栏复杂版式、纯图形标题）可能失败；失败即 `null` + 原因，不猜。
- 内置 PDF 解析对 CID 编码字体会提取出乱码或空文本；有 `pdftotext`/`pypdf` 时自动绕开。乱码检测（替换符比例）打 `encoding_suspect`。
- OCR 只在环境提供工具时进行（`OCR_TOOL` 环境变量或 tesseract）；无 OCR 时扫描件入 `scans/` 并标 `no_text_layer`。
- 标签词表（`rules/vocabulary.txt`）覆盖常见理工/生命科学词；领域外术语走 `kw:` 不受控标签（每文件≤3）。
- 问答只依据库内证据，不查外部；证据不足直接答“库内证据不足”。

## 失败处理

损坏/加密/无权限/乱码/同名不同内容/同名不同版本的处置见 `SKILL.md` 异常表。原则：批处理不中断、单条如实记状态、原件不销毁、恢复路径写进 `unresolved[].next_step`。

## 自查方法

1. `verify.py` 九项检查必须全过：输入覆盖、元数据出处、日志非破坏、落盘存在、哈希一致、契约字段、六类要素、状态诚实、落位存在。
2. `rollback.py --dry-run` 列出的删除清单应与 `operations.jsonl` 的 copy 条目一一对应；执行回滚后输入目录原件不变。
3. 重复执行 `organize.py`，`skipped` 数应等于上次落位数、`copied=0`。
4. 抽查 3 个文件：`meta.json` 中每个非空字段能在原文/目录说明中找到出处。

## 依赖

Python 3.9+ 标准库即可运行。可选增强（不装也能跑）：`pdftotext`（poppler）、`pypdf`、`pdfminer.six`、tesseract（OCR）。无第三方必装依赖，无网络请求，无账号凭证。

## 维护

规则改动只进 `rules/`，脚本行为改动需同步 `METHOD.md` 映射表与 `examples/minimal.md`。词表追加保持“规范形<TAB>同义形”格式。提交包限制：≤50 个 UTF-8 文本文件、单个 ≤500KB、合计 ≤2MB、无符号链接。
