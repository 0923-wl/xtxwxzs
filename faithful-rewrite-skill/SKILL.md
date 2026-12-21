---
name: faithful-rewrite
description: >-
  用于 editor 已圈定的保真改写：输入含 E01..E08（开发案例可见 E09）编号、黄色高亮与原生批注的 Word 原稿，逐段输出可直接粘贴的替换正文与保真核对表，写入 /app/output/result.json。只改编号段，保住事实、数字、单位、条件、引文落点、证据类型、否定范围与论断力度；不动未编号段落，不补造事实。英文段落用英文改写。凡出现保真改写、去 AI 味改写、编辑圈定段落替换任务时加载本 Skill。
---

# 保真改写

编辑已经圈定要改哪里。你要做的是把那一段改得真的更好，同时让人看不出它被人动过手脚：事实、状态、引文、力度都在原处，只是话说得更清楚、更短、更像研究者自己写的。

## 硬约束

1. 只改带编号、黄色高亮定位的段落。未编号段落、表格中的锁定文字、批注要求逐字保留的片段，一字不动。
2. `replacement` 写**整段可粘贴正文**，不带 `E01` / `【E01】` / `[E01]` 前缀。编号由字段 `id` 承担。
3. 不新增或篡改数据、对象、方法、引文；不把计划、构造示例、自述、解释写成已完成研究；不反转比较方向；不把相关写成因果；不把引文挪给另一主张；不把有限发现扩大为普遍结论。
4. 每段**至少有一处可指出的改善**（删套话、并重复、具体化、拆句、降力度、收边界）。只有原句已经清楚时才原样保留，并在 `change_note` 说明是哪一句的哪个状态/对象/边界已经写明白了。C01 E01 适用此例外。
5. 删掉拔高表述就彻底删掉，不要留一个否定回声（"并非适用于所有场景""does not prove"）——那仍是 AI 框架，还替作者说了他没说的话。
6. 英文章节用英文改写，即使批注是中文；术语、引文体例、对冲词照原文。
7. Word 批注和作者要求 > `case_specific_instruction` > 公共说明 > 本文件默认。冲突时保真优先，并在 `uncertainties` 写明。
8. 全程控制在约 15 次工具调用内。先一次性读全信息，一次性写完所有段落，最后校验一次。

## 运行次序

脚本在 `/skills/weekly-skill/scripts/`，只用 Python 3 标准库。

1. **探测**：`python3 "$SK/scripts/inspect_inputs.py" --root /app --case-id C01 --out /app/work/inputs.json`。多案例目录必须给编号；不给且扫到多个候选时输出会标 `ambiguous=true` 并列出候选，先核对编号再重跑。读 `notes`、`ambiguous`、`sha256_match`、每段的 `comments`、`highlighted`、`keep_exact`、`locked_hints` 与相邻段落。
2. **一次写全**：按下面规则处理所有编号段，写入 `/app/work/rewrites.json`。
3. **组装**：`python3 "$SK/scripts/build_result.py" --inputs /app/work/inputs.json --rewrites /app/work/rewrites.json --out /app/output/result.json`。
4. **校验**：`python3 "$SK/scripts/validate_result.py" --result /app/output/result.json --inputs /app/work/inputs.json`。`fail` 逐条修后重跑；`review` 逐条核对，确属有意的改写就在 `uncertainties` 写明，其余修回。最多两轮。

脚本拿不到 Word 时，手读 `word/document.xml` 找编号与高亮，照常交付，`status` 写 `undetermined`，不要凭题面描述重建正文。脚本退出码不代表判定，看 `verdict`。

## 诊断 → 手法

每段先定一个主要问题，再选对应手法；在 `issue` 和 `change` 里把两者写出来。

| 高亮里的问题 | 手法 | 不能误改 |
|---|---|---|
| 套话开场："随着……不断发展""值得注意的是""In recent years…" | 删掉，从真正的对象或结果起句 | 句里含对象、时间范围、研究缺口的，改成具体命题 |
| 空泛评价："具有重要意义""提供了新思路""sheds new light on" | 换成该段已有的具体内容；本段没有就删 | 作者的真实评价、文献原话 |
| 同一趋势或数字重报 | 在数据所在的那一句说一次；每个性状、阶段、取值仍各自可见 | 限定后续判断的条件、与零模型等基准的比较 |
| 机械并列："首先…其次…最后""一方面…另一方面""not only…but also" | 用一句平实的话写出真实关系（顺序、条件、依赖） | 真实步骤顺序、方案阶段 |
| 含糊风险："存在一定不足""may pose certain challenges" | 用本段自己的术语点明是哪个信号、哪个测量、哪种条件下受影响；未测的仍写未测 | 不要用另一个含糊词替换，也不要补机制 |
| 证据拔高："有力地证实了""strongly proves""是关键决定因素" | 按证据类型降级：相关写"与……相关"，零模型比较写"低于零模型预期"，访谈写"表示/报告" | 不要把拔高句改成否定回声 |
| 过度外推："适用于各类场景""applies to all settings" | 写回实际样本或研究范围作为边界；后续工作仍写建议或计划 | 不要扩大到普遍结论 |
| 高亮与同段数据自相矛盾 | 按数据和批注写，把矛盾记进 `review_flag` | 不要替作者选边还不说明 |

## 保真六查

每段改完逐项对照，核对表按文中实际出现的项目写 3–6 条，每条从原文和改稿各摘一小段**逐字引文**：

1. **数字与单位**：阿拉伯数字、百分比、区间、±、p 值、样本量一个不少不加，单位照抄。
2. **引文**：作者—年、`[n]`、`et al./等` 的数量与落点不变；不新增、不合并、不移动。
3. **否定与范围**：不/未/无/仅/只/所有/not/only/all 不丢不增，否定对象不变。
4. **力度与对冲**：可能/提示/may/suggest 同级保留；不得新增 证明/显著/必然/prove/significantly。
5. **状态与条件**：拟/将/计划/plan/will 不得写成已/结果显示/showed；设计值不是测量值；阶段顺序、零模型比较、例外说明照原样。
6. **证据类型**：观测、解释、方案、构造示例、参与者自述、文献发现各归其类；自述不是互动序列，构造示例不是数据。

`status` 用 `preserved`、`deleted (repeat)`、`deleted (stock phrasing)`、`bounded`、`needs author check`。只有逐字比对过两个引文才写 `preserved`；核对表写得比正文实际情况更满，代价大于诚实标"待作者核对"。

## 公开题面里点名的检查点

- **C01 风电检测报告**：概念方案 / 拟验证事项 / 待冻结验收值三层分清；阶段顺序和验收条件保留。E01 已清楚可原样保留并说明理由，也可等义轻改。
- **C02 生态学论文**：各性状方向、种子质量例外、零模型比较、机制解释力度保留；压缩趋势重报与套式解释。
- **C03 语码转换论文（英文）**：研究方案与构造示例、参与者自述与互动序列分开；引文归属与外推边界不越界。

## 合成示例（仅示意，不是任何案例答案）

原句：值得注意的是，已有研究表明，当湿度高于 80% 时裂纹扩展速率可能会显著增大（王伟等，2023），但该结论仅在 2 个样地中得到验证。

改句：当湿度高于 80% 时，裂纹扩展速率可能加快（王伟等，2023）；该结论目前仅在 2 个样地得到验证。

删了"值得注意的是"和冗余的"已有"；"可能会显著增大"里拔高与对冲并存，落回"可能加快"；80%、2 个样地、引文、条件"当……时"、范围"仅在"和对冲"可能"都在。

## 输出

`/app/output/result.json`，外层固定 `case_id / result / evidence / status / uncertainties`。`result` 按编号组织，每段含：

```json
{
  "E01": {
    "id": "E01",
    "original": "含编号的原文，用于回查",
    "replacement": "整段可粘贴正文，无编号前缀",
    "rewrite": "与 replacement 相同",
    "kept_unchanged": false,
    "issue": "高亮里的主要 AI 特征及位置",
    "change": "采取的手法与替代内容",
    "change_note": "改动与保住的关键点",
    "features_fixed": ["套话表态"],
    "guard_points": ["80%", "（王伟等，2023）"],
    "location": "para_idx=3",
    "ledger": ["逐项保护点"],
    "fidelity_checklist": [
      {"item": "保护点", "status": "preserved", "original_quote": "原文逐字片段", "revised_quote": "改稿逐字片段"}
    ],
    "review_flag": ""
  }
}
```

`status` 用 `success / partial / undetermined / failed`；缺项、冲突、哈希不符、待复核项写进 `uncertainties`。`evidence` 每条给出来源、定位、依据。

## 失败

| 情况 | 处理 |
|---|---|
| 多案例候选 / 编号不匹配 | 核对后用 `--case-id C01/C02/C03` 重跑；仍不明写进 `uncertainties` |
| Word 缺失或不可读 | `status=undetermined`，写明缺什么；不重建正文 |
| 脚本报错 | 手读 `document.xml`，按六查处理，照常交付 |
| 批注冲突 / 某段拿不准 | 保留更接近原句的版本，标 `needs author check` 并说明 |
| 预算不足 | 已改保留，未改标待复核，`status=partial` |

复用时只换 `input.json` 与 Word；编号模式、体裁和锁定范围在 `config/rewrite_policy.yaml` 与 `config/case_profiles.yaml` 里调，规则不随案例改。
