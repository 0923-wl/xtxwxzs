# 04 · 输出契约与状态语义

## 落盘位置

`/app/output/result.json`，UTF-8，JSON 可解析。用 `build_result.py` 生成以确保字段齐全。中间文件放 `/app/work/`。

## 外层字段

| 字段 | 类型 | 含义 |
|---|---|---|
| `case_id` | string | 案例编号，按输入实际值填写 |
| `status` | string | `success` / `partial` / `undetermined` / `failed` |
| `result` | object | 主结果，以编号（E01…）为键 |
| `evidence` | array | 来源、定位、依据或差异记录 |
| `uncertainties` | array | 未报告、冲突、权限与适用边界 |

另有 `fidelity_table`（逐条核对表展平）与 `run_record`（输入、哈希、候选案例、目标数），便于回查。

## 逐段对象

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
      {
        "item": "保护点",
        "status": "preserved",
        "original_quote": "原文逐字片段",
        "revised_quote": "改稿逐字片段"
      }
    ],
    "review_flag": ""
  }
}
```

`replacement` 必须是整段正文，粘贴后能直接替换原段；不带 `E01` / `【E01】` / `[E01]` 前缀。`build_result.py` 会自动剥掉该前缀并记入 warnings。

## 状态判定

- `success`：所有实际编号都有替换稿与核对表，未发现保真冲突。
- `partial`：部分编号完成；或存在已记录且未解决的冲突/缺项。
- `undetermined`：Word 不可读、材料缺失，或证据不足无法安全改写。
- `failed`：无法执行且无法交付任何可核对段落。

## evidence 写法

```json
{
  "source": "Word 正文/批注/表格",
  "locator": "E03 段落批注 1",
  "basis": "编辑要求压缩趋势重报；保留种子质量例外"
}
```

每条 evidence 要能回查到输入材料，不要写"根据常识""模型判断"。

## 校验输出

`validate_result.py` 打印 `verdict`：`pass`（无 error 无 review）、`review`（需逐条核对）、`fail`（必改）。`errors` 与 `review` 分开列，每条带代码，例如 `target_missing`、`literal_lost`、`negation_lost`、`strength_added`、`plan_status_lost`、`id_prefix_in_rewrite`、`checklist_missing`。脚本退出码恒为 0，判定看 `verdict`。

校验只报告可定位事实，不判断语义保真、AI 特征是否真正消除或论断力度是否恰当；这些由台账与逐项核对承担。

## 禁止事项

- 不得用外层字段替代逐段替换稿或核对表。
- 不得提交预制答案或正式测试输出作为 Skill 资源。
- 不得在文件中写入账号、密码、密钥或访问令牌。
