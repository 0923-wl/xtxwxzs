# 不确定性与缺字段（uncertainty）

## 字段级

| 情况 | 写法 |
|---|---|
| 内容中找不到该字段 | `value: null`，`missing_reason: "not_found_in_content"` |
| 无文本层（扫描件） | `value: null`，`missing_reason: "no_text_layer"` |
| 加密无法解析 | `value: null`，`missing_reason: "encrypted"` |
| 只在文件名里出现 | 可取值，但 `source: "filename"`，`confidence: "low"` |
| 只在目录/索引说明里出现 | 可取值，`source: "catalog:<file>"`，`confidence: "medium"` |
| 候选多个无法确定 | `value: null`，`missing_reason: "ambiguous:<候选列表摘要>"` |

置信度标准：`high` = 内容正文中直接出现且格式符合（DOI 正则、年份、期刊行）；`medium` = 内容出现但格式不完整，或来自目录说明；`low` = 仅文件名/启发式。

## 条目级

- `status` 取 `ok` / `skipped` / `conflict` / `error`，一个条目只有一个终态。
- `skipped` 与 `error` 都必须有 `reason`；`conflict` 必须有 `conflicts[]`（双方证据各一）。
- 运行整体状态：全部条目 ok → `success`；有 skipped/conflict/error 但主结果可用 → `partial`；主结果不可用 → `failed`。

## 话术

- 清单与 result.json 只写事实：路径、计数、哈希、证据摘录、原因码。
- 不确定就不写结论。禁止用“可能”“应该”“估计”补一个值进去。
- 未处理项单列 `unresolved[]`：`{item, reason, next_step}`，`next_step` 写具体动作（如“人工确认 DOI”“补充 OCR 后重跑 extract_meta”）。
