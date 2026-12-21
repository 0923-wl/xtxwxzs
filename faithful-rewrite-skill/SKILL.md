---
name: faithful-rewrite
description: 科研写作保真改写：读取含编辑批注与编号高亮的 Word 原稿，对圈定的 E01—E08 段落逐段产出可直接替换的去 AI 味改写稿与保真核对表，输出统一字段的结果 JSON。不改编号外段落，不改变事实、论断力度、引文归属与证据关系。
---

# 保真改写（faithful-rewrite）

编辑已圈定要处理的段落。问题不是"改不改"，而是能否把指定句段改得真正更好，同时一字不差地保住研究含义。产出是逐段可直接替换的成稿 + 保真核对表。

## 快速开始

在案例目录下执行（`<case_dir>` 指含 `input.json` 的案例目录）：

```bash
# 1. 解析 Word，提取编号目标、高亮、批注（校验 SHA-256）
python scripts/docx_targets.py --input <case_dir>/input.json --out work/targets.json

# 2. 生成改写模板（original 已预填，只需填 replacement 与核对表）
python scripts/make_template.py --targets work/targets.json --out work/rewrites.json

# 3. 按规则逐段改写 work/rewrites.json 中的 replacement / change_summary / checklist
#    规则见 references/rewrite-rules.md，字段含义见 references/output-contract.md

# 4. 组装结果（含外层统一字段）
python scripts/build_result.py --targets work/targets.json --rewrites work/rewrites.json --out /app/output/result.json

# 5. 确定性自查，按报告修复后重跑第 4 步
python scripts/check_result.py --result /app/output/result.json --targets work/targets.json
```

多个案例目录同时存在时，脚本会列出候选并要求 `--case-id C0X`，不会静默挑第一个。

## 工作流程

1. **读全篇**：先用 docx_targets.py 的输出了解全文结构（targets.json 里含每段前后文 context_before/after），理解研究主线、体裁与术语。
2. **逐段诊断**：对每个编号段，先判断具体问题属于哪一类（套话开头、排比堆叠、重复因果链、抽象拔高、机械连接词、被动堆叠），再选手法。诊断—手法对应表见 references/rewrite-rules.md 第一节。
3. **改写**：一次改一段。改写时同时盯两件事：要删什么、要保什么。保真不变量（数字、引文落点、比较方向、情态强度、计划/示例与已完成研究的区分）见 references/rewrite-rules.md 第二节，改前先扫一遍。
4. **填核对表**：每段 3—6 条，每条引用原文与改稿各一处逐字片段，标注状态。填写要求见 references/output-contract.md。
5. **自查**：跑 check_result.py，所有 error 必须清零；review 项逐条人工确认或修正。禁止跳过。
6. **交付**：确认 /app/output/result.json 存在且可解析，status 字段如实（成功/部分完成/无法判断/失败及原因）。

## 硬边界

- 只改编号段。未编号段落即使有 AI 特征也不动。
- 编号段内：高亮只定位问题，不代表只改高亮字符；段落内衔接可调。
- 编号段中未高亮的事实性文字默认逐字符保留；只有连接词、指代等纯衔接可为顺畅度做最小调整。
- 删套话时不得连带丢掉独有事实、必要限定或引文落点——丢了的算改坏，不算改好。
- 删掉拔高句后不留否定回声：不要为了"稳妥"补写原文没有的 "does not prove / 并不能证明"。
- 替换稿不以编号开头（E01、【E01】 都不行），组装脚本会剥离并记 warning。
- 不得把计划、构造示例、解释写成已完成研究；不得把描述关系写成因果。
- C01 的 E01 若原句已清楚，可原样保留并在 change_summary 说明理由，或作有实际改善的等义轻改；其余目标每段至少要有一处可指出的改善。
- 材料缺失、SHA-256 不匹配或无法安全完成时，status 如实标注并说明缺项与影响，不得编造。

## 环境与依赖

- Python 3.8+，仅标准库（zipfile、xml、re、json、hashlib），无第三方依赖，无网络需求。
- 输入：案例目录下的 input.json（指向 Word 材料相对路径及 SHA-256）。
- 输出契约：references/output-contract.md。写入路径默认 /app/output/result.json，可用 --out 覆盖。

详细用法、失败处理与复用说明见 README.md。
