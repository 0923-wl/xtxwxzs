# M02 公开开发材料运行记录

## 材料来源（如实说明）

本题公开数据集（paper2arm-task-ai-e194e609-34be03f4，version 1）只包含：
- resources/common/task-instruction.txt、output-requirements.md
- resources/cases/C01—C03/input.json（各案例 Word 的文件名、相对路径与 SHA-256）

**公开案例 P01 的 Word 本体（P01_公开开发案例.docx，SHA-256 a82d8c8c…）托管在评测执行镜像内**（environment/resources.yaml），不在公开数据集中，本地无法取得。因此本记录的全部运行基于 `tests/make_fixture.py` 生成的**合成 Word 样例**，用于验证 Skill 全链路的可执行性；合成样例不含任何真实研究数据，其结构与官方材料一致（正文段落 + 黄色高亮 + Word 原生批注 + 编号目标段）。

## 运行环境

- Windows 11 / Git Bash；Python 3.13（Skill 要求 ≥3.8，仅标准库）
- Skill 包：faithful-rewrite-skill（本目录）
- 无网络依赖，无第三方包

## 运行记录

```text
$ python tests/make_fixture.py --out selftest/materials/synthetic.docx --case-dir selftest/cases/P00 --case-id P00
fixture: selftest/materials/synthetic.docx  sha256: 2db1d61917d7a2d8...

$ python scripts/docx_targets.py --input selftest/cases/P00/input.json --out work/targets.json
case=P00 sha_match=True paragraphs=5 targets=['E01', 'E02']

$ python scripts/make_template.py --targets work/targets.json --out work/rewrites.json
template written: work/rewrites.json (2 passages)

$ （按 references/rewrite-rules.md 填写 replacement / change_summary / checklist）

$ python scripts/build_result.py --targets work/targets.json --rewrites work/rewrites.json --out output/result.json
result written: output/result.json (2 passages)

$ python scripts/check_result.py --result output/result.json --targets work/targets.json
{"verdict": "pass", "errors": [], "review": []}
```

## 关键中间产物

- targets.json：识别出 E01、E02 两个目标段；E01 高亮"本方案具有重要意义，有望显著提升检测效率"，批注"请删除无信息量拔高，保留……待验证事项与未开展状态"；E02 高亮含引文 [1]，批注要求保留比较方向与引文落点。SHA-256 与 input.json 记录一致（sha_match=True）。
- result.json：外层 case_id=P00、status=成功、evidence 含 material_sha256 与 targets_found、uncertainties 为空数组；result.passages 每段含 replacement（不带编号前缀）、change_summary、checklist（3—4 条，quote_original/quote_rewritten 逐字）。
- 自查报告：verdict=pass。

## 异常与修复记录

开发过程中发现并修复两个解析 bug：
1. 段落文本重复计数：parse_paragraph 同时遍历 w:r 与 w:t，文本翻倍 → 改为仅经 w:r 聚合文本。
2. 批注丢失：commentRangeEnd 后 active 集合被清空，目标段 comment_ids 为空、批注挂不上 → 改为记录 seen_ids 与起止偏移，按区间截取锚定文字。

修复后复测：E01/E02 批注均正确挂接，高亮与引文提取正确。

## 针对性边界测试

| 测试 | 输入 | 期望 | 实际 |
|---|---|---|---|
| 编号前缀剥离 | replacement 以 "E01 " 开头 | 剥离 + WARNING | 通过 |
| 多案例歧义 | cases/ 下两个案例目录、无 --case-id | AMBIGUOUS 退出码 4，不静默选案 | 通过 |
| 指定案例 | --case-id C01 | 正确解析该案例 | 通过 |
| SHA 校验 | 合成样例 | sha256_match=True | 通过 |

## 未覆盖与限制

- 未在官方 P01/C01—C03 Word 上运行（材料在执行镜像内，公开渠道不可得）。固定案例运行由评测 Harness 按 SKILL.md 流程执行。
- 批注样式若非 word/comments.xml 原生批注会漏提；targets 数量需与 Word 编号处数人工核对。
- 语义保真（论断力度、证据关系）依赖 rewrite-rules.md 的规则执行；check_result.py 仅覆盖机器可定位的核对项。
