#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minimal semantic change-impact analysis: record changes, query affected refs, gate revalidation."""
from __future__ import annotations
import argparse, json, sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")
from case_manager import now, read_json, write_json, event

CHANGE_TYPES = {"editorial", "terminology", "identifier", "structural",
                "parameter_material", "claim_scope", "legal_context", "source_baseline"}
CHANGES_FILE = "02_work/change-records.json"
NO_REVALIDATION = {"editorial"}  # 其余类型一律需要复核

def changes_path(root): return root / CHANGES_FILE

def load_changes(root):
    rows = read_json(changes_path(root), [])
    if not isinstance(rows, list): raise ValueError(f"{CHANGES_FILE} 必须是数组")
    return rows

def parse_dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))

def now_ms():
    """毫秒精度 UTC 时间戳：同一秒内的“先记录变更、后重跑闸门”也能正确排序。"""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

def find(rows, cid):
    for x in rows:
        if x.get("change_id") == cid: return x
    return None

def affected_refs(rec):
    return sorted(set(rec.get("changed_refs", [])) | set(rec.get("impact_refs", [])))

def change_record(a):
    if a.change_type not in CHANGE_TYPES:
        print(f"ERROR: 非法 change_type {a.change_type}，允许 {sorted(CHANGE_TYPES)}", file=sys.stderr); return 2
    if not a.changed_ref:
        print("ERROR: changed-refs 至少 1 条", file=sys.stderr); return 2
    if a.change_type == "claim_scope" and not a.approval_ref:
        print("ERROR: claim_scope 变更必须提供 --approval-ref（schema allOf 约束）", file=sys.stderr); return 2
    root = Path(a.case_dir).resolve(); rows = load_changes(root)
    if find(rows, a.change_id):
        print("ERROR: change_id 已存在", file=sys.stderr); return 2
    rows.append({"change_id": a.change_id, "change_type": a.change_type,
                 "source_version": a.source_version, "target_version": a.target_version,
                 "changed_refs": a.changed_ref, "impact_refs": a.impact_ref,
                 "approval_ref": a.approval_ref,
                 "revalidation_status": "completed" if a.change_type in NO_REVALIDATION else "required",
                 "created_at": now_ms()})
    write_json(changes_path(root), rows)
    event(root, "change.recorded", {"change_id": a.change_id, "change_type": a.change_type})
    print(f"PASS: 变更已记录 {a.change_id}（revalidation={'completed' if a.change_type in NO_REVALIDATION else 'required'}）")
    return 0

def impact_query(a):
    root = Path(a.case_dir).resolve(); rows = load_changes(root)
    rec = find(rows, a.change_id)
    if not rec:
        print("ERROR: 未找到变更记录", file=sys.stderr); return 2
    affected = affected_refs(rec)
    tasks = read_json(root / "02_work" / "tasks.json", [])
    gates = read_json(root / "04_review" / "quality-gates.json", [])
    created = parse_dt(rec["created_at"])
    rerun_tasks = [t.get("task_id") for t in tasks if isinstance(t, dict)
                   and t.get("status") == "completed"
                   and set(t.get("input_manifest", {})) & set(affected)]
    rerun_gates = [g.get("gate_id") for g in gates if isinstance(g, dict)
                   and g.get("status") in {"PASS", "WAIVED"} and g.get("artifact_ref") in set(affected)]
    # 已重跑的闸门（executed_at 晚于变更登记）不再要求重跑
    rerun_gates = [gid for gid in rerun_gates
                   if not (lambda g: g and g.get("executed_at") and parse_dt(g["executed_at"]) > created)(
                       next((g for g in gates if isinstance(g, dict) and g.get("gate_id") == gid), None))]
    if rec["change_type"] not in NO_REVALIDATION and rec["revalidation_status"] != "completed":
        rec["revalidation_status"] = "required"
        write_json(changes_path(root), rows)
    print(f"影响分析 {a.change_id}（{rec['change_type']}）：影响引用 {len(affected)} 个")
    for r in affected: print(f"- ref: {r}")
    print(f"需重跑的已完成任务 {len(rerun_tasks)} 个：{', '.join(rerun_tasks) or '无'}")
    print(f"需重跑的已通过闸门 {len(rerun_gates)} 个：{', '.join(rerun_gates) or '无'}")
    event(root, "change.impact_queried", {"change_id": a.change_id,
                                          "rerun_tasks": rerun_tasks, "rerun_gates": rerun_gates})
    return 0

def revalidation_done(a):
    root = Path(a.case_dir).resolve(); rows = load_changes(root)
    rec = find(rows, a.change_id)
    if not rec:
        print("ERROR: 未找到变更记录", file=sys.stderr); return 2
    if rec["revalidation_status"] == "completed":
        print("PASS: 该变更复核本已完成", ); return 0
    affected = set(affected_refs(rec))
    gates = read_json(root / "04_review" / "quality-gates.json", [])
    created = parse_dt(rec["created_at"])
    stale = []
    for g in gates:
        if not isinstance(g, dict) or g.get("status") not in {"PASS", "WAIVED"}: continue
        if g.get("artifact_ref") not in affected: continue
        if not g.get("executed_at") or parse_dt(g["executed_at"]) <= created:
            stale.append(f"{g.get('gate_id')}: {g.get('status')} 未在变更后重跑")
    if stale:
        print("BLOCKED: 存在变更登记后未重跑的已通过闸门，不能宣布复核完成", file=sys.stderr)
        for s in stale: print("- " + s, file=sys.stderr)
        rec["revalidation_status"] = "blocked"; write_json(changes_path(root), rows)
        return 2
    rec["revalidation_status"] = "completed"; rec["revalidated_by"] = a.approver
    rec["revalidated_at"] = now_ms()
    write_json(changes_path(root), rows)
    event(root, "change.revalidated", {"change_id": a.change_id, "approver": a.approver})
    print(f"PASS: 变更 {a.change_id} 语义复核完成（approver={a.approver}）"); return 0

def pending(a):
    root = Path(a.case_dir).resolve(); rows = load_changes(root)
    pend = [x for x in rows if x.get("revalidation_status") in {"pending", "required", "blocked"}]
    print(f"待复核变更 {len(pend)} 个")
    for x in pend:
        print(f"- {x['change_id']} [{x['change_type']}] revalidation={x['revalidation_status']}")
    return 0

def parser():
    p = argparse.ArgumentParser(description="Spec Writing V2 semantic change-impact analysis (single-user, serial writes)")
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("record"); x.add_argument("case_dir"); x.add_argument("--change-id", required=True)
    x.add_argument("--change-type", required=True); x.add_argument("--source-version", required=True)
    x.add_argument("--target-version", required=True); x.add_argument("--changed-ref", action="append", default=[])
    x.add_argument("--impact-ref", action="append", default=[]); x.add_argument("--approval-ref")
    x.set_defaults(fn=change_record)
    x = s.add_parser("impact"); x.add_argument("case_dir"); x.add_argument("--change-id", required=True); x.set_defaults(fn=impact_query)
    x = s.add_parser("done"); x.add_argument("case_dir"); x.add_argument("--change-id", required=True); x.add_argument("--approver", required=True); x.set_defaults(fn=revalidation_done)
    x = s.add_parser("pending"); x.add_argument("case_dir"); x.set_defaults(fn=pending)
    return p

if __name__ == "__main__":
    args = parser().parse_args()
    try: raise SystemExit(args.fn(args))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr); raise SystemExit(2)
