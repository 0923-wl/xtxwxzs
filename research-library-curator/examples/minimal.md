# 最小调用示例（示意，非正式案例结果）

> 以下输入与输出均为说明接口用的示意数据，不是任何正式案例的运行结果。

## 输入

`case.json`（节选）：

```json
{
  "case_id": "demo-001",
  "materials_root": "input",
  "output_contract": {
    "case_id": "",
    "status": "",
    "file_inventory": "",
    "metadata": "",
    "operation_log": "",
    "failures_and_recovery": ""
  }
}
```

材料目录 `input/`：

```
input/
  Smith_2020_Surface Energy.pdf      # 期刊论文，含 DOI
  smith2020_surface-energy (1).pdf   # 同一文件的重复下载
  2103.12345v1.pdf                   # 预印本
  2103.12345v3.pdf                   # 同文 v3（更新版本）
  catalog.csv                        # 目录：alias 与 "v1 已被 v3 取代"
```

## 调用

```bash
SKILL_ROOT=/skills/weekly-skill
python3 "$SKILL_ROOT/scripts/inventory.py"    --input input --work /app/work --out /app/output
python3 "$SKILL_ROOT/scripts/extract_meta.py" --work /app/work --out /app/output --case /input/case.json
python3 "$SKILL_ROOT/scripts/alias_match.py"  --work /app/work --out /app/output --case /input/case.json
python3 "$SKILL_ROOT/scripts/version_link.py" --work /app/work --out /app/output --case /input/case.json
python3 "$SKILL_ROOT/scripts/organize.py"     --work /app/work --out /app/output --case /input/case.json
python3 "$SKILL_ROOT/scripts/repair_index.py" --work /app/work --out /app/output --case /input/case.json
python3 "$SKILL_ROOT/scripts/build_manifest.py" --work /app/work --out /app/output --case /input/case.json
python3 "$SKILL_ROOT/scripts/make_result.py"  --case /input/case.json --out /app/output --work /app/work
python3 "$SKILL_ROOT/scripts/verify.py"       --case /input/case.json --out /app/output
```

## 示意输出

`library/`（示意）：

```
library/
  00_catalog/…                        # 清单与日志
  reference/0000_noauthor_catalog.csv
  literature/journal/2020/2020_smith_surface-energy.pdf
  literature/preprint/2021/2021_noauthor_t1a2b3c4.pdf    # v3（canonical）
  _archive/superseded/2021_noauthor_t1a2b3c4__2.pdf      # v1（保留，标注被取代）
  _archive/duplicates/2020_smith_surface-energy__2.pdf   # 重复下载副本
```

`result.json`（示意，节选）：

```json
{
  "case_id": "demo-001",
  "status": "partial",
  "file_inventory": {"file_count": 5, "ref": "00_catalog/inventory.json"},
  "metadata": {
    "Smith_2020_Surface Energy.pdf": {
      "doi": {"value": "10.1000/demo.2020.001", "source": "text:o318", "confidence": "high", "missing_reason": null},
      "authors": {"value": ["Jane Smith"], "source": "text:after-title", "confidence": "medium", "missing_reason": null}
    }
  },
  "operation_log": {"journal": "00_catalog/operations.jsonl", "entries": 5},
  "failures_and_recovery": [
    {"item": "2103.12345v1.pdf", "reason": "superseded_by_catalog_note", "next_step": "无需处理，已在 _archive/superseded 留档"}
  ],
  "sources": [{"artifact": "00_catalog/final_manifest.json", "what": "总清单"}],
  "uncertainty": [],
  "changes": {"copy_policy": "原文件不动，回滚=按日志删除库内副本"}
}
```

要点：`status` 为 `partial` 是因为存在留档/复核条目（本例中 v1 被取代、存在重复副本），不是失败；`verify.py` 九项检查全过才交付。
