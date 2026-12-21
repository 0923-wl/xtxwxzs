# 04 · 输出契约与状态语义

## 落盘位置

`/app/output/result.json`。UTF-8 编码，JSON 可解析。使用 `build_result.py` 生成以确保字段齐全。

工作中间文件（`inputs.json`、`rewrites.json`）放在 `/app/work/`，不是提交物，但保留便于复现。

## 外层字段

| 字段 | 类型 | 含义 |
|---|---|---|
| `case_id` | string | 案例编号，如 `C01`、`C02`、`C03`；按输入实际值填写 |
| `result` | object | 主结果，以编号（E01…）为键，逐段交付替换稿与核对表 |
| `evidence` | array | 来源、定位、依据或差异记录 |
| `status` | string | `success` / `partial` / `undetermined` / `failed` |
| `uncertainties` | array | 未报告、冲突、权限与适用边界 |

## 逐段对象

```json
{
  "original": "编号段落原文（逐字符）",
  "replacement": "可直接粘贴替换的整段成稿",
  "editor_request": "批注/作者要求原文或准确转述",
  "ledger": ["台账条目"],
  "fidelity_checklist": [
    {"item": "台账条目", "status": "preserved", "evidence": "成稿对应文字"}
  ],
  "changes": ["改动及改善理由"],
  "notes": "保留原句理由 / 冲突说明 / 无法改善说明"
}
```

- `original` 必须与 Word 中该编号段落逐字符一致（脚本会从解析结果自动填入）。
- `replacement` 是整段，不是片段；粘贴后应能直接替换原段。
- `status` 取值与外层一致；逐段出现困难时该段可写 `partial`，但外层须如实汇总。

## 状态判定

- `success`：所有实际编号都有替换稿与核对表，未发现保真冲突。
- `partial`：部分编号完成；或存在已记录且未解决的冲突/缺项。
- `undetermined`：材料存在但无法判断研究成果状态或证据归属，不能安全改写。
- `failed`：Word 不可读、批注与正文冲突到无法执行、或整案无法完成。

## evidence 写法

```json
{"source": "Word 正文/批注/表格", "locator": "E03 段落批注 1", "basis": "编辑要求压缩趋势重报；保留种子质量例外"}
```

每条 evidence 要能被评审回查到输入材料，不要写"根据常识""模型判断"。

## 最小示例（非真实案例，仅示意字段）

```json
{
  "case_id": "C01",
  "result": {
    "E01": {
      "original": "示例原文",
      "replacement": "示例成稿",
      "editor_request": "压缩重复表述",
      "ledger": ["[状态] 拟验证"],
      "fidelity_checklist": [
        {"item": "[状态] 拟验证", "status": "preserved", "evidence": "拟验证"}
      ],
      "changes": ["删除无信息量框架句"],
      "notes": ""
    }
  },
  "evidence": [{"source": "Word 批注", "locator": "E01", "basis": "按编辑委托处理"}],
  "status": "success",
  "uncertainties": []
}
```

## 禁止事项

- 不得把外部字段（如 `status`）当作替段稿或核对表的替代品。
- 不得提交预制答案或正式测试输出作为 Skill 资源。
- 不得在文件中写入账号、密码、密钥或访问令牌。
