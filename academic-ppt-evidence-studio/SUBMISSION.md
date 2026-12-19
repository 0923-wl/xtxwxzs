# SUBMISSION — Academic PPT Evidence Studio

## 好任务

把论文、实验记录或组会材料转成学术汇报时，真正的难点不是“生成文字”，而是三件事：

1. **取舍与页序**：哪些结果单独占一页，方法压到几条，图 3 和图 4 谁先出现。
2. **证据不漂移**：页面上的数字、单位、图号、表号必须能回到原文，不能按印象取整或凭空画图。
3. **可编辑、可复核、可回退**：模板字体/配色/页脚不能被覆盖；改一页不能改坏母版；导出后要能检查裁切与溢出，并且能回到上一版。

这正是科研人员在组会、开题、答辩、评审中反复要做、但通用 Agent 最容易做错的真实任务。

## 好作品

本作品是一个可被 Agent 直接加载的 Skill：`SKILL.md` 定义触发条件、硬约束、流程和输出契约；`scripts/` 提供可重复运行的解析、规划、生成、渲染、校验与回退脚本。

### 关键流程

1. **解析真实输入**：读取 `/input/case.json`、`/input/task.md` 和其中列出的材料；从任务文本中识别页数、受众、时长、模板/起始 deck 与编辑指令。
2. **抽取证据**：PDF 逐页取文本并提取原图；DOCX/PPTX 用 OOXML 或 python-docx/python-pptx 读取；识别 `Figure/Fig./图 N`、`Table/表 N` 及图注，建立“图注—图片—页码”绑定。
3. **证据优先规划**：每页一个主张句，配 2–4 条要点；每条要点带章节/页码/原文摘录；数字逐字核对，未通过的数字会被标记 `[数值待核对]` 而不是被“修正”。
4. **模板槽位填充**：提供模板时基于原 `Presentation()` 添加页，按 layout 名称选择标题/正文/图片版式，填充 placeholder 时优先改 run，保留主题、母版、字体与页脚。
5. **局部编辑与版本**：编辑模式下只改指定页的指定形状，记录 before/after；`rollback.py` 可从上一次备份恢复。
6. **渲染与校验**：先尝试 office renderer；不可用时用同一份 `slide_model.json` 通过 PyMuPDF 绘制真实 PDF/PNG 预览。校验 PPTX 可打开、页数、备注、证据覆盖、数字溯源、文本溢出估计和预览完整性。
7. **结构化输出**：`/app/output/result.json` 包含 `case_id`、状态、演示稿、页级证据映射、渲染、变更记录、来源、不确定性和 `output_contract` 原字段逐项填充。

### 输入输出

- **输入**：`case.json`（案例、材料、模板、编辑指令、`output_contract`）+ `task.md`（任务要求）+ 实际材料文件。
- **输出**：`presentation.pptx`、`presentation_preview.pdf`、`preview/slide-*.png`、`evidence_map.json`、`slide_plan.json`、`version_log.json`、`checks.json`、`run_log.json`、`result.json`。
- **适用**：论文/科研材料 → 学术汇报、组会、答辩、开题、中期；按指令局部编辑；图表原图插入；导出渲染检查。
- **不适用**：无材料编造数据、纯文字润色、商业路演美化、PPT 软件开发。遇到这些情况会明确写入 `uncertainties`。

### 一键运行

```bash
python scripts/run_skill.py \
  --case /input/case.json \
  --task /input/task.md \
  --work /app/work \
  --out /app/output
```

示例见 `examples/`。

## 好效果

### 与公开高分作品的差异

本题公开排行榜当前最高分为 83 分（2026-12-19 查看，前四名并列）。这些作品普遍完成了“能生成 PPT”的基本面，但失分风险集中在：证据映射不够逐页、版本/diff 记录不足、导出渲染检查不充分、异常处理说明偏薄。

本作品针对这些失分点做了可验证的增量：

| 评分项 | 本作品的可见证据 |
|---|---|
| 实际效果 40 | 每页 `evidence_map` 条目；页脚直接显示来源与定位；speaker notes 写明讲解顺序；PDF/PNG 真实预览；`checks.json` 记录逐项结果 |
| 使用增益 25 | 同一输入可重复运行的脚本；页数/受众自动解析；模板与起始 deck 自动识别；数字自动核对，减少返工 |
| 创新增益 15 | 证据优先页序规划 + 模板槽位填充 + 原图绑定 + 局部编辑 diff + 回退，形成基础 Agent 难以稳定同时做到的组合能力 |
| 可靠体验 10 | 出错不崩：`parse/build/render/validate` 分级降级；缺图、扫描 PDF、字体缺失、渲染失败均写入 `uncertainties` |
| 生态贡献 10 | 文档、示例、依赖说明、可复用脚本、页级金标准格式、已知限制齐全，全部为 UTF-8 文本 |

### 对比说明

平台会提供基础 Agent 与 Skill Agent 的公平对照；本提交**不编造基准分数**，也不把示例当正式结果。本地自测只验证：脚本能跑通、PPTX 可以打开、页数与计划一致、证据映射覆盖全部页、预览文件齐备、数字无未溯源残留。

### 本地自测记录

运行 `examples/minimal_case.json` 后，产物包含可打开 PPTX、PDF 预览、逐页 PNG、`evidence_map.json`、`checks.json` 与 `result.json`。自测结果以实际运行生成的 `checks.json` 为准，不在此处写死分数。
