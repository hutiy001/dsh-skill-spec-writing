#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Minimal runnable task DAG engine. Single-user, serial writes; metadata only."""
from __future__ import annotations
import argparse, hashlib, json, os, sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")
from case_manager import now, read_json, write_json, event

TASK_STATUSES = {"pending", "running", "blocked", "failed", "completed", "cancelled"}
TASKS_FILE = "02_work/tasks.json"

def tasks_path(root): return root / TASKS_FILE

def load_tasks(root):
    rows = read_json(tasks_path(root), [])
    if not isinstance(rows, list): raise ValueError(f"{TASKS_FILE} 必须是数组")
    return rows

def find(rows, task_id):
    for x in rows:
        if x.get("task_id") == task_id: return x
    return None

def file_sha(root, rel):
    p = root / rel
    if p.is_symlink() or not p.is_file(): return None
    return hashlib.sha256(p.read_bytes()).hexdigest()

def check_acyclic(rows, task_id, depends_on):
    graph = {x["task_id"]: list(x.get("depends_on", [])) for x in rows if isinstance(x, dict) and x.get("task_id")}
    graph[task_id] = list(depends_on)
    seen, stack = set(), set()
    def visit(n):
        if n in stack: raise ValueError(f"依赖成环：{' -> '.join(list(stack) + [n])}")
        if n in seen: return
        seen.add(n); stack.add(n)
        for d in graph.get(n, []): visit(d)
        stack.discard(n)
    for n in graph: visit(n)

def manifest_errors(root, task):
    errs = []
    for rel, want in sorted(task.get("input_manifest", {}).items()):
        got = file_sha(root, rel)
        if got is None: errs.append(f"{rel}：文件缺失或为符号链接")
        elif got != want: errs.append(f"{rel}：SHA-256 与清单不符（输入已过期）")
    return errs

def is_runnable(rows, task):
    return task["status"] == "pending" and all(
        (find(rows, d) or {}).get("status") == "completed" for d in task.get("depends_on", []))

def task_add(a):
    root = Path(a.case_dir).resolve()
    case = read_json(root / "case.json")
    if not isinstance(case, dict) or not case.get("case_id"):
        print("ERROR: case.json 缺失或无效，请先 case init", file=sys.stderr); return 2
    rows = load_tasks(root)
    if find(rows, a.task_id): print("ERROR: task_id 已存在", file=sys.stderr); return 2
    for d in a.depends_on:
        if not find(rows, d): print(f"ERROR: 依赖任务不存在：{d}", file=sys.stderr); return 2
    check_acyclic(rows, a.task_id, a.depends_on)
    manifest = {}
    for item in a.input:
        if "=" not in item: print(f"ERROR: 输入清单格式应为 相对路径=SHA256：{item}", file=sys.stderr); return 2
        rel, sha = item.split("=", 1)
        if len(sha) != 64: print(f"ERROR: SHA-256 必须为 64 位十六进制：{item}", file=sys.stderr); return 2
        manifest[rel] = sha.lower()
    rows.append({"task_id": a.task_id, "case_id": case["case_id"], "stage": a.stage, "status": "pending",
                 "depends_on": a.depends_on, "attempt": 1, "baseline_version": a.baseline_version,
                 "input_manifest": manifest, "output_refs": [], "created_at": now(), "completed_at": None})
    write_json(tasks_path(root), rows)
    event(root, "task.added", {"task_id": a.task_id, "depends_on": a.depends_on})
    print(f"PASS: 任务已登记 {a.task_id}（pending）"); return 0

def task_start(a):
    root = Path(a.case_dir).resolve(); rows = load_tasks(root); t = find(rows, a.task_id)
    if not t: print("ERROR: 未找到任务", file=sys.stderr); return 2
    if t["status"] not in {"pending", "blocked", "failed", "completed"}:
        print(f"ERROR: 任务状态为 {t['status']}，不可启动", file=sys.stderr); return 2
    for d in t.get("depends_on", []):
        dep = find(rows, d)
        if not dep or dep["status"] != "completed":
            print(f"ERROR: 前置任务 {d} 未完成，任务应保持 blocked", file=sys.stderr); return 2
    errs = manifest_errors(root, t)
    if errs:
        t["status"] = "blocked"; t["stale_reason"] = "输入清单校验失败"; write_json(tasks_path(root), rows)
        print("BLOCKED: 输入清单过期，任务已转 blocked", file=sys.stderr)
        for e in errs: print("- " + e, file=sys.stderr)
        return 2
    if t["status"] in {"failed", "completed"}: t["attempt"] += 1
    t["status"] = "running"
    write_json(tasks_path(root), rows)
    event(root, "task.started", {"task_id": a.task_id, "attempt": t["attempt"]})
    print(f"PASS: 任务 {a.task_id} 已启动（attempt={t['attempt']}）"); return 0

def task_complete(a):
    root = Path(a.case_dir).resolve(); rows = load_tasks(root); t = find(rows, a.task_id)
    if not t: print("ERROR: 未找到任务", file=sys.stderr); return 2
    if t["status"] != "running": print(f"ERROR: 仅 running 任务可完成（当前 {t['status']}）", file=sys.stderr); return 2
    t["status"] = "completed"; t["completed_at"] = now()
    if a.output_ref: t["output_refs"] = sorted(set(t.get("output_refs", [])) | set(a.output_ref))
    # 结果过期传播：依赖本任务且已完成/失败的下游任务转为 blocked（stale）
    stale = []
    for x in rows:
        if x.get("task_id") == a.task_id: continue
        if a.task_id in x.get("depends_on", []) and x["status"] in {"completed", "failed"}:
            x["status"] = "blocked"; x["stale_reason"] = f"前置任务 {a.task_id} 已重跑，结果过期"
            stale.append(x["task_id"])
    write_json(tasks_path(root), rows)
    event(root, "task.completed", {"task_id": a.task_id, "stale_downstream": stale})
    print(f"PASS: 任务 {a.task_id} 已完成" + (f"；下游过期任务已转 blocked：{', '.join(stale)}" if stale else "")); return 0

def task_fail(a):
    root = Path(a.case_dir).resolve(); rows = load_tasks(root); t = find(rows, a.task_id)
    if not t: print("ERROR: 未找到任务", file=sys.stderr); return 2
    if t["status"] != "running": print(f"ERROR: 仅 running 任务可标记失败（当前 {t['status']}）", file=sys.stderr); return 2
    t["status"] = "failed"; t["failure_reason"] = a.reason
    write_json(tasks_path(root), rows)
    event(root, "task.failed", {"task_id": a.task_id, "reason": a.reason})
    print(f"FAIL: 任务 {a.task_id} 已标记失败（attempt={t['attempt']}）"); return 1

def task_cancel(a):
    root = Path(a.case_dir).resolve(); rows = load_tasks(root); t = find(rows, a.task_id)
    if not t: print("ERROR: 未找到任务", file=sys.stderr); return 2
    if t["status"] == "completed": print("ERROR: 已完成任务不可取消", file=sys.stderr); return 2
    t["status"] = "cancelled"; write_json(tasks_path(root), rows)
    event(root, "task.cancelled", {"task_id": a.task_id}); print(f"PASS: 任务 {a.task_id} 已取消"); return 0

def task_list(a):
    root = Path(a.case_dir).resolve(); rows = load_tasks(root)
    runnable = [t["task_id"] for t in rows if is_runnable(rows, t)]
    print(f"任务共 {len(rows)} 个；当前可运行：{', '.join(runnable) if runnable else '（无）'}")
    for t in rows:
        line = f"- {t['task_id']} [{t['status']}] stage={t['stage']} attempt={t['attempt']} deps={','.join(t.get('depends_on', [])) or '无'}"
        if t.get("stale_reason"): line += f"  stale: {t['stale_reason']}"
        print(line)
    return 0

def recover(a):
    """恢复校验：结构一致性 + 输入清单复核 + 过期传播修复。"""
    root = Path(a.case_dir).resolve(); errors = []
    try: rows = load_tasks(root)
    except (OSError, json.JSONDecodeError, ValueError) as e:
        print(f"BLOCKED: {TASKS_FILE} 无法读取：{e}", file=sys.stderr); return 2
    ids = set()
    for i, t in enumerate(rows):
        if not isinstance(t, dict): errors.append(f"tasks[{i}] 必须是对象"); continue
        tid = t.get("task_id")
        if not tid or tid in ids: errors.append(f"tasks[{i}] task_id 缺失或重复")
        ids.add(tid)
        if t.get("status") not in TASK_STATUSES: errors.append(f"tasks[{i}] 状态无效")
        if not isinstance(t.get("attempt"), int) or t["attempt"] < 1: errors.append(f"tasks[{i}] attempt 无效")
        for d in t.get("depends_on", []):
            if d not in ids: errors.append(f"tasks[{i}] 依赖 {d} 不存在（可能是前向引用，稍后复核）")
    check_acyclic(rows, "__root__", [])
    # 依赖一致性：已完成任务的前置必须都已完成，否则转 blocked
    fixed = 0
    for t in rows:
        if not isinstance(t, dict): continue
        if t["status"] == "completed":
            bad = [d for d in t.get("depends_on", []) if (find(rows, d) or {}).get("status") != "completed"]
            if bad:
                t["status"] = "blocked"; t["stale_reason"] = f"恢复校验：前置 {','.join(bad)} 未处于 completed"
                fixed += 1
    # 输入清单复核：completed/running 任务的清单与当前文件不符 → blocked（stale）
    for t in rows:
        if not isinstance(t, dict) or t["status"] not in {"completed", "running"}: continue
        errs = manifest_errors(root, t)
        if errs:
            t["status"] = "blocked"; t["stale_reason"] = "恢复校验：输入清单过期"
            fixed += 1
            for e in errs: print("- " + e, file=sys.stderr)
    if errors:
        print("BLOCKED: 恢复校验发现结构错误", file=sys.stderr)
        for e in errors: print("- " + e, file=sys.stderr)
        return 2
    if fixed:
        write_json(tasks_path(root), rows)
        event(root, "task.recovered", {"fixed": fixed})
        print(f"PASS: 恢复校验完成；已修复 {fixed} 个过期/不一致任务（转 blocked）")
    else:
        print("PASS: 恢复校验完成；无过期或不一致任务")
    return 0

def parser():
    p = argparse.ArgumentParser(description="Spec Writing V2 task DAG engine (single-user, serial writes)")
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("add"); x.add_argument("case_dir"); x.add_argument("--task-id", required=True); x.add_argument("--stage", required=True)
    x.add_argument("--depends-on", action="append", default=[]); x.add_argument("--baseline-version", default="1.0.0")
    x.add_argument("--input", action="append", default=[], metavar="相对路径=SHA256"); x.set_defaults(fn=task_add)
    x = s.add_parser("start"); x.add_argument("case_dir"); x.add_argument("--task-id", required=True); x.set_defaults(fn=task_start)
    x = s.add_parser("complete"); x.add_argument("case_dir"); x.add_argument("--task-id", required=True); x.add_argument("--output-ref", action="append", default=[]); x.set_defaults(fn=task_complete)
    x = s.add_parser("fail"); x.add_argument("case_dir"); x.add_argument("--task-id", required=True); x.add_argument("--reason", required=True); x.set_defaults(fn=task_fail)
    x = s.add_parser("cancel"); x.add_argument("case_dir"); x.add_argument("--task-id", required=True); x.set_defaults(fn=task_cancel)
    x = s.add_parser("list"); x.add_argument("case_dir"); x.set_defaults(fn=task_list)
    x = s.add_parser("recover"); x.add_argument("case_dir"); x.set_defaults(fn=recover)
    return p

if __name__ == "__main__":
    args = parser().parse_args()
    try: raise SystemExit(args.fn(args))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr); raise SystemExit(2)
