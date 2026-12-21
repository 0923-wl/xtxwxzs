#!/usr/bin/env python3
"""Phase 6b — write /app/output/result.json covering every output_contract field."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    case_id_of,
    contract_fields,
    load_case,
    log_line,
    read_json,
    write_json,
)

# substring patterns -> manifest provider name
PATTERNS = [
    ("case_id", "case_id"),
    ("status", "status"),
    ("outcome", "status"),
    ("inventory", "inventory"),
    ("file_list", "files"),
    ("files", "files"),
    ("清单", "files"),
    ("metadata", "metadata"),
    ("元数据", "metadata"),
    ("tag", "tags"),
    ("标签", "tags"),
    ("label", "tags"),
    ("version", "versions"),
    ("版本", "versions"),
    ("dedup", "versions"),
    ("duplicate", "duplicates"),
    ("去重", "duplicates"),
    ("operation", "operations"),
    ("log", "operations"),
    ("change", "operations"),
    ("journal", "operations"),
    ("日志", "operations"),
    ("rollback", "operations"),
    ("fail", "failures"),
    ("error", "failures"),
    ("skip", "failures"),
    ("conflict", "failures"),
    ("recovery", "failures"),
    ("失败", "failures"),
    ("冲突", "failures"),
    ("answer", "answers"),
    ("question", "answers"),
    ("search", "answers"),
    ("query", "answers"),
    ("检索", "answers"),
    ("问答", "answers"),
    ("index", "index"),
    ("catalog", "index"),
    ("repair", "index"),
    ("索引", "index"),
    ("coverage", "coverage"),
    ("summary", "summary"),
    ("summary_zh", "summary"),
    ("note", "notes"),
    ("备注", "notes"),
    ("source", "sources"),
    ("evidence", "sources"),
    ("出处", "sources"),
    ("uncertainty", "uncertainty"),
    ("不确定", "uncertainty"),
    ("library", "library"),
    ("directory", "library"),
    ("目录", "library"),
    ("path", "paths"),
    ("hash", "hashes"),
    ("哈希", "hashes"),
    ("permission", "permissions"),
    ("权限", "permissions"),
]


def provider_for(name: str) -> str:
    low = name.lower()
    for pat, prov in PATTERNS:
        if pat in low:
            return prov
    return "unknown"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=False, default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", required=False, default=None)
    args = ap.parse_args()

    out = Path(args.out)
    cat = out / "00_catalog"
    case = load_case(args.case) if args.case else {}
    manifest = read_json(cat / "final_manifest.json")
    placement = read_json(cat / "placement.json") if (cat / "placement.json").exists() else {}
    vg = read_json(cat / "version_graph.json") if (cat / "version_graph.json").exists() else {}
    answers = read_json(cat / "answers.json") if (cat / "answers.json").exists() else {}
    index = read_json(cat / "index_repair.json") if (cat / "index_repair.json").exists() else {}

    cid = case_id_of(case)
    fields = contract_fields(case)

    files_short = [{
        "relpath": e["relpath"], "library_path": e.get("library_path"),
        "sha256": e.get("sha256"), "type": e.get("type"),
        "disposition": e.get("disposition"), "role": e.get("role"),
        "title": e["metadata"]["title"].get("value"),
        "year": e["metadata"]["year"].get("value"),
        "doi": e["metadata"]["doi"].get("value"),
    } for e in manifest.get("files", [])]

    failures = []
    for e in manifest.get("files", []):
        if e["status"] != "ok" or e.get("disposition") in {"review", "conflict"}:
            failures.append({"relpath": e["relpath"], "status": e["status"],
                             "disposition": e.get("disposition"),
                             "flags": e.get("flags"),
                             "recovery": "见 00_catalog/final_manifest.json#unresolved"})
    for u in manifest.get("unresolved", []):
        failures.append({"item": u.get("item"), "reason": u.get("reason"),
                         "next_step": u.get("next_step")})

    versions_short = {
        "families": [{"family_id": f["family_id"], "canonical": f["canonical"],
                      "members": [{"id": x["id"], "role": x["role"]} for x in f["members"]]}
                     for f in vg.get("families", [])],
        "duplicates": vg.get("duplicates", []),
    }

    providers = {
        "case_id": cid,
        "status": None,  # filled below
        "inventory": {"file_count": manifest["counts"]["input_files"],
                      "input_root": manifest.get("input_root"),
                      "ref": "00_catalog/inventory.json"},
        "files": files_short,
        "metadata": {e["relpath"]: e["metadata"] for e in manifest.get("files", [])},
        "tags": {e["relpath"]: e["tags"] for e in manifest.get("files", [])},
        "versions": versions_short,
        "duplicates": {"exact": vg.get("duplicates", []),
                       "near": vg.get("near_duplicates", [])},
        "operations": {"journal": "00_catalog/operations.jsonl",
                       "journal_entries": manifest.get("operations", {}).get("journal_entries"),
                       "rollback": manifest.get("operations", {}).get("rollback")},
        "failures": failures,
        "answers": answers.get("answers", []),
        "index": index if index.get("status") != "skipped" else {"status": "skipped",
                                                                "reason": index.get("reason")},
        "coverage": manifest.get("coverage"),
        "summary": None,  # filled below
        "notes": [],
        "sources": [
            {"artifact": "00_catalog/inventory.json", "what": "输入清单与哈希"},
            {"artifact": "00_catalog/meta.json", "what": "元数据及逐字段出处"},
            {"artifact": "00_catalog/alias_map.json", "what": "别名对齐证据"},
            {"artifact": "00_catalog/version_graph.json", "what": "版本关系与 canonical 决策"},
            {"artifact": "00_catalog/placement.json", "what": "归档落位与标签"},
            {"artifact": "00_catalog/operations.jsonl", "what": "操作日志"},
            {"artifact": "00_catalog/final_manifest.json", "what": "总清单"},
            {"artifact": "00_catalog/verification_report.json", "what": "自查报告"},
        ],
        "uncertainty": manifest.get("unresolved", []),
        "paths": {"library": "library/", "catalog": "00_catalog/"},
        "hashes": {e["relpath"]: e.get("sha256") for e in manifest.get("files", [])},
        "permissions": manifest.get("coverage", {}).get("permissions_and_provenance", []),
    }

    unresolved = manifest.get("unresolved", [])
    ok_all = all(e["status"] == "ok" for e in manifest.get("files", [])) and not unresolved
    any_result = bool(manifest.get("files"))
    status = "success" if ok_all and any_result else ("partial" if any_result else "failed")
    providers["status"] = status

    organized = manifest["counts"]["organized"]
    total = manifest["counts"]["input_files"]
    providers["summary"] = {
        "text": f"输入 {total} 个文件，落位 {organized} 个；"
                f"版本族 {vg.get('family_count', 0)} 个，重复副本 {len(vg.get('duplicates', []))} 组；"
                f"未决 {len(unresolved)} 项。",
        "counts": manifest.get("counts"),
        "status": status,
    }

    # ---- bind contract fields; never drop one
    result = {"case_id": cid, "status": status}
    unknown_filled = []
    for name in fields:
        if name in ("case_id", "status"):
            continue
        prov = provider_for(name)
        if prov == "unknown":
            result[name] = {
                "value": providers.get("summary"),
                "note": f"契约字段 '{name}' 未识别到专用映射；填入运行摘要，来源见 sources",
            }
            unknown_filled.append(name)
        else:
            result[name] = providers[prov]

    # always-on honesty block, even when contract does not name them
    result.setdefault("sources", providers["sources"])
    result.setdefault("uncertainty", providers["uncertainty"])
    result["changes"] = {
        "journal": "00_catalog/operations.jsonl",
        "copy_policy": "默认 copy：原文件不动，回滚=按日志删除库内副本",
        "entries": manifest.get("operations", {}).get("journal_entries"),
    }
    if unknown_filled:
        result["contract_notes"] = {
            "unmapped_fields": unknown_filled,
            "rule": "未识别字段填摘要并不省略；如需精确映射，人工补充后重跑",
        }

    write_json(out / "result.json", result)
    log_line(Path(args.work) if args.work else out / "00_catalog",
             f"- make_result: status={status} contract_fields={len(fields)} unmapped={len(unknown_filled)}")
    print(f"result.json: status={status} fields={len(fields)} unmapped={len(unknown_filled)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
