# faithful-rewrite — 科研写作保真改写 Skill

对 Word 原稿中编号圈定的段落做去 AI 味改写，逐段交付可直接替换的成稿与保真核对表，不改编号外内容，不改变事实、论断力度、引文归属与证据关系。

## 目录结构

| 文件 | 作用 |
|---|---|
| SKILL.md | 入口：用途、触发条件、流程、硬边界 |
| references/rewrite-rules.md | 诊断—手法对应表、保真不变量、改写力度、核对表写法 |
| references/output-contract.md | result.json 字段契约与可回查性要求 |
| scripts/docx_targets.py | 解析 Word（正文/表格/黄色高亮/原生批注），校验 SHA-256，提取编号目标 |
| scripts/make_template.py | 生成改写模板（original 预填，只填 replacement 与核对表） |
| scripts/build_result.py | 组装统一外层字段的结果 JSON，自动剥离编号前缀并记警告 |
| scripts/check_result.py | 确定性自查：目标齐全、逐字引文回查、数字/引文保留、新增力度词检测 |
| tests/make_fixture.py | 生成合成 Word 样例（含高亮与批注），用于自检复现 |
| runs/M02_public_case_run.md | 公开开发材料运行记录（M02） |

## 使用步骤

```bash
python scripts/docx_targets.py --input <案例目录>/input.json --out work/targets.json
python scripts/make_template.py  --targets work/targets.json --out work/rewrites.json
# 人工/AI 按 references/rewrite-rules.md 填 replacement、change_summary、checklist
python scripts/build_result.py   --targets work/targets.json --rewrites work/rewrites.json --out /app/output/result.json
python scripts/check_result.py   --result /app/output/result.json --targets work/targets.json
```

复用到新案例：只需新案例的 input.json + Word 材料，无其他配置。`--case-id` 用于多案例目录消歧；`--out` 自定义输出路径。

## 依赖与环境

- Python 3.8+，仅标准库（zipfile / xml / re / json / hashlib），无第三方包，无网络需求。
- 输入 Word 需为标准 .docx（OOXML）；批注需为 Word 原生批注（word/comments.xml）。

## 限制与失败处理

| 情况 | 表现 | 处理 |
|---|---|---|
| input.json 缺 material.path | 脚本报错退出码 2 | 手工指定 --input 指向 docx |
| Word 不存在 / SHA-256 不匹配 | 退出码 3 / targets.json 中 sha256_match=false | 如实在 status 与 uncertainties 中说明，不得伪造材料 |
| 未识别到编号段 | 打印 WARNING | 人工检查编号格式（支持 【E01】/E01：/[E01] 等写法） |
| 多案例目录未指定 | AMBIGUOUS 退出码 4 | 加 --case-id C0X |
| 编号格式非常规 | 目标漏提 | 先人工核对 targets 数量与 Word 编号处数一致 |

## 自查与复现

`tests/make_fixture.py` 可生成不含真实数据的合成 Word，完整复现 M02 中记录的自检链路（见 runs/M02_public_case_run.md）。正式案例材料以各案例 input.json 中的 SHA-256 为准。
