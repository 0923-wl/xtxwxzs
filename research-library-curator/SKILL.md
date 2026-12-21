---
name: research-library-curator
description: 科研文献与资料库批量整理技能：盘点文件与权限、从文件内容提取元数据、按类型与年份归档、规范命名、识别重复下载与版本关系（预印本/正式版/补充材料/修订版）、解析目录别名与版本说明、修复目录索引、回答库内检索问题，并产出可复核清单与可回滚操作日志。当任务涉及文献分类、资料归档、标签生成、批量重命名、去重、版本区分、资料库盘点/整理/修复、库内检索问答时使用。Use for research library curation: inventory, metadata extraction, classification, renaming, dedup, preprint/published version linking, catalog repair, in-library Q&A.
---

# research-library-curator

科研资料库整理技能。目标是把一批混杂的科研文件变成结构化、可检索、可交接的资料库，同时完整保留版本关系与操作痕迹。

## 边界

- 负责：盘点、归档分类、元数据、标签、命名、去重、版本关系、索引修复、库内检索问答、清单与日志。
- 不负责：单篇精读、全文翻译、写作润色、文献检索发现（找库外的新文献）。

## 运行环境

| 项 | 值 |
|---|---|
| 案例输入 | `/input/case.json`、`/input/task.md` |
| 材料根目录 | 以 case.json 指定为准；未指定则 `/input` 下的全部文件 |
| 工作目录 | `/app/work`（中间产物） |
| 交付目录 | `/app/output`（最终结果、`result.json`、组织后的资料库） |
| 技能根目录 | 本文件所在目录，记为 `SKILL_ROOT`；脚本在 `$SKILL_ROOT/scripts/` |
| 工具清单 | 运行环境的 `environment/resources.yaml`（依次在 `/input/environment/`、`/app/environment/`、`environment/` 下找） |

执行任何脚本前先设：

```bash
SKILL_ROOT="$(cd "$(dirname "$0")" && pwd)"   # 或手动指向本 SKILL.md 所在目录
mkdir -p /app/work /app/output
```

PDF/OCR 工具按可用性降级：`pdftotext` → `pypdf` → `pdfminer.six` → 内置 zlib 流解析。`extract_meta.py` 自动完成该降级并把实际用到的解析器记入来源字段。若 `resources.yaml` 指向了专用 pdf-text/ocr 工具，可设 `PDF_TEXT_TOOL` / `OCR_TOOL` 环境变量指向其命令，脚本会优先调用。

## 不可违背的规则

1. **不编造。** 元数据只允许来自：文件内容、文件系统事实、case 提供的目录/说明文件。禁止补造作者、年份、DOI、期刊、页码。拿不准写 `null` 并给 `missing_reason`，同时列入 `uncertainty`。
2. **整理必须落到文件系统。** 分类、命名、去重的结论必须物化为 `/app/output/library/` 下的真实目录与文件；不接受只在回复里给建议清单。
3. **版本全保留。** 预印本、正式版、补充材料、修订版都留档，不删除、不覆盖。同哈希的重复下载只让 canonical 进正册，其余副本原样留档于 `_archive/duplicates/` 并记 `duplicate_of`。
4. **一切改动进日志。** 每条 copy/move/skip/flag 操作追加写入 `00_catalog/operations.jsonl`（append-only），字段含 src、dst、sha256、reason、rule、ts。`rollback.py` 能按日志逆序撤销。
5. **幂等。** 同一输入重复运行不得产生重复副本、重复条目或新的冲突；已整理文件应显示 `already_organized` 并跳过。
6. **如实汇报。** `result.json` 必须包含 case 输出契约中的每一个字段（字段名以 case.json 为准）外加 `case_id`；`status` 只能取 `success` / `partial` / `failed`，部分完成必须写明未覆盖范围；跳过、冲突、失败分开记录，不把未完成写成完成。

## 执行流水线

按阶段顺序执行。脚本路径均以 `$SKILL_ROOT/scripts/` 开头。每阶段把 stdout 追加到 `/app/work/run_log.md`，一行一事实（命令、耗时、条目数、告警）。

### Phase 0 — 契约绑定

1. 通读 `/input/case.json` 与 `/input/task.md`。
2. 从 case.json 提取：`case_id`（或 `id`）、材料路径、输出契约（`output_contract` 或同义字段列出的结果字段）、附加任务（索引修复、检索问答等）。
3. 若有 `environment/resources.yaml` 与执行约定文档，读取一次，确认可用工具。
4. 把契约字段列表原样保存到 `/app/work/contract_fields.json`，后续 Phase 6 逐项填充。

### Phase 1 — 盘点

```bash
python3 "$SKILL_ROOT/scripts/inventory.py" --input <材料根目录> --work /app/work --out /app/output
```

产出 `00_catalog/inventory.json`：每个文件的相对路径、大小、mtime、sha256、扩展名、真实类型（魔数嗅探）、可读/可写、PDF 文本层有无、无法读取的原因。目录与权限一并记录。此文件是后续所有清单的基准。

### Phase 2 — 元数据提取

```bash
python3 "$SKILL_ROOT/scripts/extract_meta.py" --work /app/work --out /app/output
```

产出 `00_catalog/meta.json`。每条元数据字段结构为：

```json
{"value": "…", "source": "text:o120", "confidence": "high|medium|low", "missing_reason": null}
```

缺字段时 `value` 为 `null`，`missing_reason` 说明原因（如 `no_text_layer`、`not_found_in_content`、`encrypted`）。扫描件、加密 PDF、疑似乱码（`encoding_suspect`）单独打标，按 taxonomy 归入 `scans/` 或 `_review/`，不丢弃。

### Phase 3 — 别名与版本关系

```bash
python3 "$SKILL_ROOT/scripts/alias_match.py"   --work /app/work --out /app/output --case /input/case.json
python3 "$SKILL_ROOT/scripts/version_link.py"  --work /app/work --out /app/output --case /input/case.json
```

- `alias_map.json`：文件名、内容标题、目录条目别名三者对齐，记录匹配方法（doi / hash / 标题归一 / 别名表 / 模糊）与证据；目录提供的 DOI/标题会回填元数据缺口（来源标 `catalog:`）。
- `version_graph.json`：版本族聚类（DOI → arXiv ID → 标题+第一作者+年份 → 标题模糊≥0.92），节点角色（preprint / published / accepted_manuscript / supplementary / revision / erratum / administrative / unknown），边（same_doi、same_arxiv、title+author+year、title-fuzzy、same_sha256、supersedes_note），以及每族的 canonical 决策与依据。case 提供的管理性版本说明（“已被 X 取代”“修订版”之类）作为一等证据接入，冲突时在 `conflicts` 中列出双方证据。

### Phase 4 — 归档组织

```bash
python3 "$SKILL_ROOT/scripts/organize.py" --work /app/work --out /app/output
```

默认 copy 模式（原文件不动，副本入库，回滚=删副本）。目标结构与命名规则见 `$SKILL_ROOT/rules/taxonomy.md`、`$SKILL_ROOT/rules/naming.md`。同名不同内容一律不覆盖：先按命名模板改名，仍冲突则加 `__2`、`__3` 后缀，并把先到者外的条目挂到 `_review/conflicts/` 等待人工裁决。标签生成在本阶段顺带完成，词表与粒度规则见 `$SKILL_ROOT/rules/tags.md`。

### Phase 5 — 索引修复与库内问答（case 提出才做）

```bash
python3 "$SKILL_ROOT/scripts/repair_index.py"   --work /app/work --out /app/output --case /input/case.json
python3 "$SKILL_ROOT/scripts/answer_queries.py" --work /app/work --out /app/output --case /input/case.json --task-md /input/task.md
```

- case 带目录/索引文件（含条目、别名、版本说明）时，`repair_index.py` 逐条对账：命中（附匹配方法）、缺失、游离、歧义四类状态，输出修复后的索引与 `index_repair.json`。
- case 提出检索问题时（case.json 的 `questions` 字段，或 task.md 中的编号问题），`answer_queries.py` 只依据清单内证据回答，每个答案带出处（文件路径 + 字段/页码 + 证据摘录≤300字）；证据不足就答“库内证据不足”，并写清缺什么。

### Phase 6 — 清单与结果

```bash
python3 "$SKILL_ROOT/scripts/build_manifest.py" --work /app/work --out /app/output
python3 "$SKILL_ROOT/scripts/make_result.py"     --case /input/case.json --out /app/output
```

- `final_manifest.json`：全部文件逐条（原路径、入库路径、哈希、类型、元数据及出处、标签及出处、版本角色、终态），并按题面要求逐一交代六类要素：文件类型、元数据字段、目录层级、重复文件、版本差异、权限与来源。
- `result.json`：字段名完全取自 Phase 0 记录的输出契约，另加 `case_id`；主结果字段从清单取值，`sources` 列出每个结论的来源文件，`uncertainty` 与 `changes` 如实填写。契约里认不出的字段不许省略：填可得的最接近内容并在值旁注明来源，实在无解写 `null` 并注明。

### Phase 7 — 自查

```bash
python3 "$SKILL_ROOT/scripts/verify.py" --case /input/case.json --out /app/output
```

检查项：输入文件 100% 有终态；每个元数据值有出处或是 null+原因；无覆盖/删除动作；日志哈希与磁盘一致；result.json 契约字段齐全；六类要素齐备。任何一项失败先修复再重跑对应阶段，verify 报告随结果一并交付。

## 模型判断的使用纪律

预算上限是硬约束（64 次请求、900 秒、单响应 16384 token），把确定性工作交给脚本：

- 脚本产出的清单、哈希、匹配结果不要在对话里重新推理一遍；直接用。
- 只有 `meta.json` / `alias_map.json` / `version_graph.json` 标记 `ambiguous` 或 `conflict` 的条目才动用模型判断，判断时只读该条目的短摘录（≤300 字）与候选列表，不整篇读 PDF。
- 判断结果写回 `/app/work/llm_decisions.json`：`{file, question, decision, evidence_excerpt, alternative}`。清单构建时作为补充证据引用，来源标注 `llm-judgment`。
- 单个案例的模型请求控制在 20 次以内；脚本一次失败先看报错改参数重跑，不要换思路重写。

## 异常处理

| 情况 | 处置 |
|---|---|
| 损坏文件 / 无法解析 | 记 `status=error` + 原因，移入 `_review/unclassified/`，不中断批处理 |
| 加密 PDF | 记 `encrypted`，元数据只取文件系统事实，列入 `failures` |
| 扫描件无文本层 | 记 `no_text_layer`；有 OCR 工具就跑 OCR 再提元数据，没有则入 `scans/` + `_review/no_text_layer/` |
| 提取文本疑似乱码 | 记 `encoding_suspect`，尝试 utf-8/latin-1 修复；修复失败保留原始字节哈希并降级置信度 |
| 同名不同内容 | 按命名模板加后缀，双双入库，冲突挂 `_review/conflicts/`，绝不覆盖 |
| 同名不同版本 | 走版本关系流程；各版本全保留，canonical 入正册，其余入 `_archive/superseded/` 或按类型目录并标注角色 |
| 权限不足 | 记 `permission_denied`，只读能读的；总表 `failures` 里写明路径与缺的权限 |
| 磁盘满 / 写入失败 | 停止写入，保留已完成部分，`status=partial` 并写明中断位置 |

## 输出风格

对外交付物用工程记录口径：稳定字段名、条目化、带路径与计数。总结段落只写事实与数量，不写修辞。禁止出现“作为 AI”“让我们”“首先我想”一类过程叙述；过程信息只进 `run_log.md`。

## 最小调用示例

见 `$SKILL_ROOT/examples/minimal.md`（示例数据，仅说明接口，不是正式案例结果）。
