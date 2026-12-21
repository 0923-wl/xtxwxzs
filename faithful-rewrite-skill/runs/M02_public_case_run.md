# M02 · 运行记录（公开材料与合成自检样例）

本记录只写实际做过的事。合成样例不是比赛案例，不产生任何成绩结论。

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
因此本记录的段落级运行使用 `tests/make_fixture.py` 生成的**合成自检样例 P00**，
用于验证解析、批注读取、高亮定位、台账、组装与校验链路；不作为 P01 成绩或效果证据。

## 2. 合成输入（实际使用）

- 文件：`selftest/materials/P00_selfcheck.docx`（由 `tests/make_fixture.py` 生成，非比赛材料）
- 结构：5 个段落，其中 2 段未编号（只读上下文），3 段带编号与黄色高亮（E01、E02、E09）
- 批注：3 条原生 Word 批注，分别给出编辑委托
- 故意设置的陷阱：E01 空转套话、E02 趋势重报与重复解释、E09 把构造示例写成普遍结论且带引文 `[3]`
- 未编号段落含数字 `42` 与引文 `[7]`，用于验证只读上下文不被改写

## 3. 配置

- `config/rewrite_policy.yaml`：默认配置，未改动
- `config/case_profiles.yaml`：未改动（P00 不在档案中，按通用规则处理）
- Python 3.x 标准库；无第三方依赖；无网络请求

## 4. 实际执行的命令

```bash
python3 submission/tests/make_fixture.py \
  --out selftest/materials/P00_selfcheck.docx --case-dir selftest/cases/P00

python3 submission/scripts/inspect_inputs.py \
  --root selftest --out selftest/work/inputs.json

python3 submission/scripts/build_result.py \
  --inputs selftest/work/inputs.json --template selftest/work/rewrites.json

# 填写台账、替换稿与核对表后：
python3 submission/scripts/build_result.py \
  --inputs selftest/work/inputs.json \
  --rewrites selftest/work/rewrites_final.json \
  --out selftest/output/result.json

python3 submission/scripts/validate_result.py \
  --result selftest/output/result.json \
  --inputs selftest/work/inputs.json \
  --out selftest/work/validation.json
```

## 5. 解析结果

`inputs.json` 读到 3 个目标，编号与批注均正确提取：

- E01 批注：`请删除无信息量套话，但保留回馈评价这一研究对象。`
- E02 批注：`趋势重报与套式解释需压缩；保留A高于B的比较方向与两项可能解释。`
- E09 批注：`Keep the constructed-example status and citation [3].`

每个目标都记录了整段原文、黄色高亮字符范围、上下文段落与来源路径。

修复记录：首版 `docx_read.py` 在批注范围结束后丢失批注 ID；已改为同时记录"出现过的批注 ID"，
复测后 3 条批注全部正确关联到对应段落。

## 6. 输出（实际成稿）

| 编号 | 成稿 |
|---|---|
| E01 | E01 回馈评价在教育研究中已受到关注，本研究将其作为分析对象。 |
| E02 | E02 研究结果显示 A 组高于 B 组，该差异在后续测量中保持一致；这一差异可能与学习投入和教师反馈有关。 |
| E09 | E09 In this context, the constructed example suggests a possible pattern rather than demonstrating a general finding [3]. |

每段均写入 `ledger`（对象/状态/力度/比较/解释/引文/锁定）、`fidelity_checklist`
（逐项 status 与成稿证据）和 `changes`。外层字段 `case_id=P00`、`status=success`、
`evidence` 三条、`uncertainties` 为空。

## 7. 校验结果

```
ok: true
checked_targets: [E01, E02, E09]
errors: []
warnings: []
```

校验覆盖：外层四字段、编号齐全、逐段字段齐全、原文一致性、数字与引文逐字符保留、
批注中显式引号锁定的短语、可疑凭证字符串。校验后移除了"高亮短语必须出现在成稿中"的
误报警告——高亮正是编辑目标，不应要求保留。

## 8. 缺失与限制

- 未取得官方 P01 Word；本记录不能作为 P01 效果证据。
- 未取得 C01/C02/C03 Word；没有对固定案例做任何改写或分数验证。
- 校验脚本只做确定性检查，不判断语义保真、AI 特征是否真正消除或论断力度是否恰当；
  这些由 SKILL.md 步骤 1/4 的台账与逐项核对承担。
- 合成样例只有 3 个目标；固定案例的 8 个目标未按真实材料演练。
- 未进行任何 A/B 配对运行，未声称任何基准分数。

## 9. 复现方式

从本包根目录执行第 4 节命令即可完整复现。合成样例由脚本确定性生成，不含随机性。
