# 输出契约

## result.json 结构

写入 `/app/output/result.json`（默认路径，可用 --out 覆盖）。外层五个统一字段，语义不得改变：

```json
{
  "case_id": "C01",
  "result": {
    "passages": [
      {
        "target_id": "E01",
        "original_excerpt": "原文关键句（≤120字，便于评审对照）",
        "replacement": "可直接替换整段的改写稿（不带编号前缀）",
        "keep_as_is": false,
        "change_summary": "删了什么、并了什么、保了什么（1-2句）",
        "checklist": [
          {
            "item": "核对点名称，如：数字保留",
            "quote_original": "原文逐字片段",
            "quote_rewritten": "改稿逐字片段",
            "status": "kept|preserved|adjusted|pending|dropped"
          }
        ]
      }
    ]
  },
  "evidence": {
    "material_file": "C01_固定案例.docx",
    "material_sha256": "5578e0ba...",
    "sha256_match": true,
    "targets_found": ["E01","E02","E03","E04","E05","E06","E07","E08"],
    "source": "Word 正文+原生批注，经 scripts/docx_targets.py 解析"
  },
  "status": "成功|部分完成|无法判断|失败及原因",
  "uncertainties": ["如：某段批注要求与作者范围冲突，按……处理"]
}
```

## 字段规则

- `target_id` 必须与 Word 中编号逐字一致（E01…E08；公开案例另有 E09）。
- `replacement` 是**整段**替换稿：评审会直接粘贴替换原段。不带编号前缀。
- `keep_as_is` 仅用于 C01 E01 原样保留的情形，此时 replacement 必须与原文逐字相同，change_summary 说明理由。
- `checklist.status` 取值：
  - kept：该内容逐字保留；
  - preserved：等义保留（措辞变了、含义和力度没变）；
  - adjusted：按编辑委托做了调整（如压缩重复）；
  - pending：无法机器确认，需人工复核；
  - dropped：原内容被删除（仅用于套话/重复），必须在 item 里写明删除理由。
- `status` 外层字段如实取值：全部目标完成且自查通过=成功；有目标无法安全改写=部分完成；材料缺失=无法判断或失败及原因。
- `uncertainties` 记录：批注含糊处、SHA 不匹配、解析异常、适用边界。没有就给空数组。

## 可回查性

评审要能从每条 checklist 的 quote_original 反查到原稿位置、从 quote_rewritten 反查到替换稿。引文必须逐字复制，长度以能定位为准（约 8—40 字）。禁止从记忆转写引文。
