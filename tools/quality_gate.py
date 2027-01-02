#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minimal quality-gate ledger: PASS requires executed evidence; final aggregation gate."""
from __future__ import annotations
from datetime import datetime, timezone
import argparse, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")
from case_manager import now, read_json, write_json, event

def now_ms():
    """毫秒精度 UTC 时间戳：与变更记录（毫秒级 created_at）可比，同秒内后跑的闸门不会被判早。"""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

GATE_STATUSES = {"PASS", "FAIL", "BLOCKED", "NOT_RUN", "WAIVED"}
GATES_FILE = "04_review/quality-gates.json"

def gates_path(root): return root / GATES_FILE

def load_gates(root):
    rows = read_json(gates_path(root), [])
    if not isinstance(rows, list): raise ValueError(f"{GATES_FILE} 必须是数组")
    return rows

def find(rows, gate_id):
    for x in rows:
        if x.get("gate_id") == gate_id: return x
    return None

def load_evidence(root):
    rows = read_json(root / "03_evidence" / "evidence.json", [])
    return rows if isinstance(rows, list) else []

def gate_run(a):
    if a.result not in GATE_STATUSES:
        print(f"ERROR: 非法 status {a.result}，允许 {sorted(GATE_STATUSES)}", file=sys.stderr); return 2
    if a.result == "PASS":
        if not a.evidence_ref:
            print("ERROR: PASS 必须至少 1 条 evidence-ref（无证据不得 PASS）", file=sys.stderr); return 2
        ev_ids = {x.get("evidence_id") for x in load_evidence(Path(a.case_dir).resolve()) if isinstance(x, dict)}
        missing = [e for e in a.evidence_ref if e not in ev_ids]
        if missing:
            print(f"ERROR: 证据未登记于 03_evidence/evidence.json：{', '.join(missing)}", file=sys.stderr); return 2
    if a.result == "WAIVED":
        if not (a.approver and a.reason and a.scope):
            print("ERROR: WAIVED 必须提供 --approver --reason --scope", file=sys.stderr); return 2
    if a.result in {"FAIL", "BLOCKED"} and not a.finding:
        print(f"ERROR: {a.result} 必须至少 1 条 --finding", file=sys.stderr); return 2
    root = Path(a.case_dir).resolve(); rows = load_gates(root)
    rec = find(rows, a.gate_id)
    if rec:
        if rec["status"] == "PASS" and a.result != "PASS":
            print(f"ERROR: 闸门 {a.gate_id} 已为 PASS，不得降级（需走变更影响流程）", file=sys.stderr); return 2
        rec.update({"status": a.result, "check_id": a.check_id, "executed_at": now_ms(),
                    "evidence_refs": a.evidence_ref, "findings": a.finding})
    else:
        rec = {"gate_id": a.gate_id, "artifact_ref": a.artifact_ref, "status": a.result,
               "check_id": a.check_id, "executed_at": now_ms(), "evidence_refs": a.evidence_ref,
               "findings": a.finding}
        rows.append(rec)
    if a.result == "WAIVED":
        rec["waiver"] = {"approver": a.approver, "reason": a.reason, "scope": a.scope, "approved_at": now()}
    write_json(gates_path(root), rows)
    event(root, "gate.run", {"gate_id": a.gate_id, "status": a.result})
    print(f"PASS: 闸门 {a.gate_id} 已记录 {a.result}"); return 0

def final_gate(a):
    root = Path(a.case_dir).resolve(); rows = load_gates(root)
    if a.required_gate:
        required = a.required_gate
    else:
        # 默认必查集合排除聚合闸门自身：上一轮 G-final 的 FAIL 记录不得污染本轮聚合
        required = [x.get("gate_id") for x in rows
                    if isinstance(x, dict) and x.get("gate_id") and x.get("check_id") != "final_aggregation"]
    if not required:
        print("BLOCKED: 无已登记闸门，最终闸门不成立（NOT_RUN ≠ PASS）", file=sys.stderr); return 2
    findings, blockers = [], []
    for gid in required:
        g = find(rows, gid)
        if g is None:
            blockers.append(f"{gid}: NOT_RUN（未登记）"); continue
        if g["status"] == "PASS": continue
        if g["status"] == "WAIVED":
            findings.append(f"{gid}: WAIVED（{g.get('waiver', {}).get('approver', '?')}）"); continue
        blockers.append(f"{gid}: {g['status']}" + (f"（{g['findings'][0]}…）" if g.get("findings") else ""))
    final_status = "PASS" if not blockers else ("FAIL" if any(": FAIL" in b for b in blockers) else "BLOCKED")
    rec = find(rows, a.gate_id)
    if rec and rec["status"] == "PASS":
        print(f"ERROR: 最终闸门 {a.gate_id} 已为 PASS，不得重算降级", file=sys.stderr); return 2
    entry = {"gate_id": a.gate_id, "artifact_ref": f"case:{a.case_dir}", "status": final_status,
             "check_id": "final_aggregation", "executed_at": now(),
             "evidence_refs": sorted({e for gid in required for e in (find(rows, gid) or {}).get("evidence_refs", [])}),
             "findings": blockers + findings}
    if rec: rec.update(entry)
    else: rows.append(entry)
    write_json(gates_path(root), rows)
    event(root, "gate.final", {"gate_id": a.gate_id, "status": final_status})
    for b in blockers: print("- " + b, file=sys.stderr)
    for f in findings: print("- " + f)
    print(f"{'PASS' if final_status == 'PASS' else 'FAIL' if final_status == 'FAIL' else 'BLOCKED'}: 最终闸门 {a.gate_id} = {final_status}")
    return 0 if final_status == "PASS" else (1 if final_status == "FAIL" else 2)

def parser():
    p = argparse.ArgumentParser(description="Spec Writing V2 quality-gate ledger (single-user, serial writes)")
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("run"); x.add_argument("case_dir"); x.add_argument("--gate-id", required=True)
    x.add_argument("--artifact-ref", required=True); x.add_argument("--check-id", required=True)
    x.add_argument("--result", required=True); x.add_argument("--evidence-ref", action="append", default=[])
    x.add_argument("--finding", action="append", default=[])
    x.add_argument("--approver"); x.add_argument("--reason"); x.add_argument("--scope"); x.set_defaults(fn=gate_run)
    x = s.add_parser("final"); x.add_argument("case_dir"); x.add_argument("--gate-id", required=True)
    x.add_argument("--required-gate", action="append", default=[]); x.set_defaults(fn=final_gate)
    return p

if __name__ == "__main__":
    args = parser().parse_args()
    try: raise SystemExit(args.fn(args))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr); raise SystemExit(2)
