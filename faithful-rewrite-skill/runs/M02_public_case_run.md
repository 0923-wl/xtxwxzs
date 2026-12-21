# M02 · 运行记录（公开材料与合成自检样例）

本记录只写实际做过的事。合成样例不是比赛案例，不产生成绩结论。

## 1. 材料来源状态

已通过 `playground task download --challenge-id ai-e194e609` 取得公开数据集
`paper2arm-task-ai-e194e609-34be03f4@1`，共 6 个文件：

| 路径 | SHA-256（前 16 位） | 用途 |
|---|---|---|
| `public-manifest.json` | 85bd0c27d68927ab | 运行环境与资源清单 |
| `resources/common/task-instruction.txt` | 332bdb82bb38140e | 共用任务说明 |
| `resources/common/output-requirements.md` | 5b54489c7f49ee526 | 共用输出要求 |
| `resources/cases/C01/input.json` | bdf780d2171bbe397 | 固定案例输入描述 |
| `resources/cases/C02/input.json` | d69afa0d5caf73b94 | 固定案例输入描述 |
| `resources/cases/C03/input.json` | 54f45f36c799746d73 | 固定案例输入描述 |

三个 `input.json` 均指向 `materials/C0X_固定案例.docx`，但公开数据集**不含 Word 文件本体**；
题面提到的 P01 公开开发案例 Word 也不在该数据集中。Word 正文在执行镜像中提供。
因此段落级运行使用 `tests/make_fixture.py` 生成的**合成自检样例 P00**，
用于验证解析、批注读取、高亮定位、台账、组装与校验链路；不作为 P01 成绩或效果证据。

## 2. 合成输入

- 文件：`selftest/materials/P00_selfcheck.docx`（脚本生成，非比赛材料）
- 结构：5 个段落，2 段未编号（只读上下文），3 段带编号与黄色高亮（E01、E02、E09）
- 批注：3 条原生 Word 批注；E01 批注含"逐字保留"，用于测试锁定提示
- 陷阱：E01 空转套话、E02 趋势重报与重复解释、E09 把构造示例写成普遍结论且带引文 `[3]`
- 未编号段落含数字 `42` 与引文 `[7]`，用于验证只读上下文不被改写

## 3. 配置

- `config/rewrite_policy.yaml`：新增 `case_id`、`fail_on_ambiguous_case`、
  `rewrite_id_prefix_forbidden`、`tool_call_budget: 15`；其余默认
- `config/case_profiles.yaml`：未改动
- Python 3.x 标准库；无第三方依赖；无网络请求

## 4. 实际执行的命令

```bash
python3 submission/tests/make_fixture.py \
  --out selftest/materials/P00_selfcheck.docx --case-dir selftest/cases/P00

python3 submission/scripts/inspect_inputs.py \
  --root selftest --case-id P00 --out selftest/work/inputs.json

python3 submission/scripts/build_result.py \
  --inputs selftest/work/inputs.json \
  --rewrites selftest/work/rewrites_final.json \
  --out selftest/output/result.json

python3 submission/scripts/validate_result.py \
  --result selftest/output/result.json \
  --inputs selftest/work/inputs.json \
  --out selftest/work/validation.json
```

另做了两项针对性测试：

```bash
# 多案例歧义：复制出 C01 后不给 --case-id
python3 submission/scripts/inspect_inputs.py --root selftest --out selftest/work/amb.json
# 编号前缀：给 E01 的 replacement 加 "E01 " 再组装
python3 submission/scripts/build_result.py --inputs selftest/work/inputs.json \
  --rewrites selftest/work/rewrites_prefix.json --out selftest/output/prefix.json
```

## 5. 解析结果

`inputs.json` 读到 3 个目标，编号、批注、高亮范围与上下文均正确提取；新增字段实测：

- `keep_exact`：E09 抽出 `3` 与 `[3]`
- `locked_hints`：E01 抽出 `逐字`
- `keep_as_is_hint`：本样例为 false
- `location`：`para_idx=1 / 3 / 4`
- `sha256_match`：合成样例未声明哈希，故为 false，已按设计写入 `run_record` 而非阻断

修复记录：首版 `docx_read.py` 在批注范围结束后丢失批注 ID，已改为记录"出现过的批注 ID"，复测通过。
优化轮新增 `negation_lost` 检查后，误把"不断发展"的"不"当作否定词，已用 `不(?!断|仅|过)` 排除，复测通过。
`build_result.py` 漏拷 `change_note` 导致校验报缺字段，已补，复测通过。

## 6. 输出（实际成稿）

| 编号 | 成稿（可粘贴正文，无编号前缀） |
|---|---|
| E01 | 回馈评价在教育研究中已受到关注，本研究将其作为分析对象。 |
| E02 | 研究结果显示 A 组高于 B 组，该差异在后续测量中保持一致；这一差异可能与学习投入和教师反馈有关。 |
| E09 | In this seminar, the constructed example illustrates one possible pattern [3]. |

每段写入 `issue`、`change`、`change_note`、`guard_points`、`ledger`、
`fidelity_checklist`（3–6 条，每条带原文与改稿逐字引文）。外层 `case_id=P00`、
`status=success`、`evidence` 三条、`uncertainties` 为空。

E09 的写法按公开迭代记录里指出的"拔高句不要留否定回声"调整：删掉 `proves` 与
`general finding`，不再写成 `does not prove` 或 `rather than a general finding`。

## 7. 校验结果

主链路：

```
verdict: pass
checked_targets: [E01, E02, E09]
errors: []
review: []
```

针对性测试：

- 多案例不给编号：`ambiguous=true`，`case_candidates=['C01','P00']`，notes 明确提示不要静默选第一个；给 `--case-id C01` 后 `selected_case_id=C01`、`ambiguous=false`。
- 编号前缀：`build_result.py` 自动剥掉 `E01 ` 并记 warning，校验不误报。

校验覆盖：外层四字段、编号齐全、字段齐全、原文一致、数字/引文/图表号保留、
否定词、力度词、状态词、长度比、编号前缀、核对表状态与逐字引文、锁定短语、可疑凭证字符串。

## 8. 缺失与限制

- 未取得官方 P01/C01/C02/C03 的 Word；没有对它们做任何改写，也**没有 A/B 配对运行**，不报告任何基准分数或效果数字。
- 校验脚本只检查可定位事实，不判断语义保真、AI 特征是否真正消除或论断力度是否恰当。
- 合成样例只有 3 个目标；固定案例的 8 个目标未按真实材料演练。
- 优化方向的依据来自公开可查的两份迭代记录：`hehekevin/boerproduct` 的 v2→v3 说明
  （平台 69.6667 后诊断出多案例选案静默、编号前缀、过度保守三处缺陷）与
  `jgwy/research-skills` 的 SKILL.md（诊断—手法表、删拔高不留否定回声、核对表逐字引文、约 15 次工具调用）。
  这些是公开材料里的实测结论，不是本包自己跑出的分数。

## 9. 复现方式

从本包根目录执行第 4 节命令即可完整复现。合成样例由脚本确定性生成，无随机性。
