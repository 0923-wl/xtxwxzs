---
name: weekly-skill
description: 从论文/科研材料生成或局部编辑可编辑学术演示稿，强制保留页级证据映射、模板槽位约束、原图绑定、渲染预览、逐页 diff 与版本回退。用于 academic presentation、paper to slides、学术汇报、组会 PPT、答辩 PPT、图表插入、PPT 局部编辑、导出渲染检查等场景。
license: MIT
metadata:
  display_name: Academic PPT Evidence Studio
  version: "1.0.0"
  author: WorkBuddy
  category: scientific-writing
---

# Academic PPT Evidence Studio

把真实科研材料变成可讲、可改、可复核的学术演示稿。核心不是“把摘要塞进文本框”，而是**每页一个主张，每个主张都能回到原文位置**。

## 何时使用 / 不适用

**使用**：输入包含论文 PDF/文本/图片/表格，需要生成或编辑学术 PPT；需要保留图号、表号、单位、引用；需要导出可编辑 pptx 与预览；需要重复运行不塌版。

**不适用**：纯文学润色、从零做商业路演、没有材料却要求编造数据、要求替用户做学术结论判断。遇到这些情况只做有限生成并在 `uncertainties` 中说明，不编造事实。

## 总原则（硬约束）

1. **先读实际文件**：`/input/case.json`、`/input/task.md` 与其中列出的材料都要真实读取；不得根据标签或题名猜测论文内容。
2. **数字零编造**：页面上的数字、单位、图号、表号必须逐字出现在材料中；不能按印象取整。脚本会自动核对，未通过的数字会被删除或标记 `[数值待核对]`。
3. **图表只引用原图**：优先使用论文原图及原图注；只有材料提供数据表且任务明确要求重绘时才重绘。禁止生成“看起来像”的曲线。
4. **模板优先**：如果提供起始 pptx/potx，必须基于它新增或编辑，保留母版、主题、字体、配色与页脚；不要用全新空白稿覆盖模板。
5. **局部编辑**：任务要求修改某一页时，只改指定页与指定形状，记录 before/after，不得连带改坏其他页。
6. **诚实交付**：失败、缺图、OCR 不可用、字体缺失、页数超限都要写进 `uncertainties`；不得声称已渲染却没渲染。

## 标准执行流程

### 0. 环境检查

```bash
python /skills/weekly-skill/scripts/run_skill.py \
  --case /input/case.json \
  --task /input/task.md \
  --work /app/work \
  --out /app/output
```

脚本会依次完成：解析输入 → 抽取材料 → 规划页序 → 生成 pptx → 渲染 PDF/PNG → 校验 → 写 `result.json`。若某些路径不同，用 `--help` 查看参数，或手动执行各子脚本；最终仍要产出 `/app/output/result.json`。

### 1. 解析输入

- 读取 `case.json`，提取 `case_id`、任务要求、材料路径、模板/起始 deck、编辑指令和 `output_contract`。
- 读取 `task.md`，用正则提取页数、受众、时长、模板路径与特殊约束；中文和英文都要识别。
- materials 可能是 list/dict/嵌套字符串；脚本会递归找出存在的 pdf/docx/pptx/txt/md/json 文件。

### 2. 抽取证据

- PDF：逐页取文本，抽取图片并保存为 `assets/fig_pageXX_imgYY.*`；记录页码。
- DOCX/PPTX：优先用 python-docx/python-pptx；不可用时解包 OOXML 读文本。
- 识别 `Figure/Fig./图 N` 与 `Table/表 N` 及图注；把图注、图片路径、页码绑定在一起。
- 若 PDF 文本极少，标记 `possible_scanned_pdf`；有 OCR 工具则调用，无则诚实标记，不假装有正文。

### 3. 规划页序

按任务指定的页数生成 `slide_plan.json`。默认叙事骨架：

1. 标题页：研究题目 + 一句话结论（若原文支持）
2. 汇报路线：问题 → 方法 → 结果 → 限制
3. 研究问题：为什么做，原文定位
4. 方法：最多 4 条，保留术语/符号
5. 关键结果 1：带数字与证据定位
6. 关键结果 2 / 图表：原图 + 原图注 + 定位
7. 讨论与限制：不得把作者没说的限制写成事实
8. 结论：只总结已证内容
9. 参考文献/附录（任务要求时）

每页结构固定为：`role`, `title`, `bullets`, `evidence`, `figure`, `notes`, `uncertainties`。标题必须是主张句，不是“方法/结果”这类栏目名。

### 4. 生成可编辑演示稿

- 有模板：用 `Presentation(template)` 添加页，按标题/正文/图片布局名选择 layout；填充 placeholder，不改 theme/master。
- 无模板：用 16:9 默认母版，统一字体层级（标题 28–32pt，正文 18–22pt，注释 10–12pt）。
- 图片用原图，按原始比例缩放；图注单独文本框，保留“图 N / Figure N”与单位。
- 每页写 speaker notes，包含讲解顺序和证据定位。
- 编辑模式：若 `case.json` 提供 `edits` 或任务明确给出“第 N 页改成…”，只改对应页形状，生成 `version_log.json`，可用 `scripts/rollback.py` 回退。

### 5. 渲染与校验

- 优先尝试系统 office renderer；不可用时用 `render_preview.py` 从同一份 slide_plan 生成 PDF/PNG（真实绘制，不是占位图）。
- 校验：pptx 可打开、页数正确、notes 存在、证据覆盖每页、数字全部可溯源、图片未被裁切、文本未溢出边界。
- 任何失败都要记录到 `checks.json` 与 `run_log.json`，并反映在 `result.json` 的 `status`。

### 6. 输出契约

`/app/output/result.json` 必须包含：

- `case_id`：原样取自 case.json
- `status`：`completed` / `partial` / `failed`
- `presentation`：pptx 路径、页数、每页 role/title/evidence
- `evidence_map`：页级证据映射（章节/页码/图号/表号/原文摘录）
- `render`：pdf 与各页 png 路径、渲染方式、是否成功
- `changes`：逐页 before/after diff
- `sources`：实际读取的文件及定位
- `uncertainties`：缺失、无法核对、降级处理
- `output_contract`：遍历 case.json 中原有 `output_contract` 字段并逐项填充，未知字段写 `null` 并在 uncertainties 说明

同时输出 `presentation.pptx`、`presentation_preview.pdf`、`preview/slide-01.png...`、`evidence_map.json`、`slide_plan.json`、`version_log.json`、`checks.json`、`run_log.json`。

## 最小示例

见 `examples/minimal_case.json` 与 `examples/minimal_task.md`。示例输出是**示意**，不代表正式案例结果。

```bash
python scripts/run_skill.py --case examples/minimal_case.json \
  --task examples/minimal_task.md --work /tmp/demo-work --out /tmp/demo-out
```

## 已知限制

- 扫描版 PDF 若无 OCR 工具，只能抽取图片与页码，正文不可核对。
- 位图中的曲线数值无法可靠取数时，只引用原图，不重绘。
- 模板槽位严重不足时，会新增文本框但保持模板字体/配色，并记录到 `changes`。
- 预览渲染器在缺少 office renderer 时使用布局忠实的自绘 PDF；它用于检查排版与裁切，不承诺与 PowerPoint 像素级一致。
