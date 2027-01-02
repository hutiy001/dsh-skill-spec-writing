#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Dependency-free single-user case ledger. Metadata only; never edits source documents."""
from __future__ import annotations
import argparse, hashlib, json, os, sys, tempfile, uuid
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = "1.0.0"
APPLICATION_TYPES = {"invention", "utility_model", "design", "undetermined"}
WORKFLOW_MODES = {"new_application", "amendment", "office_action", "reexamination", "analysis", "other"}
TECHNICAL_FORMS = {"product", "method", "material", "system", "process", "combination", "other"}
FACT_STATUSES = {"unverified", "conflicted", "confirmed", "superseded"}
TRACE_SUPPORT = {"direct", "implicit", "derived", "unsupported", "pending"}
TRACE_REVIEW = {"not_reviewed", "accepted", "rejected", "needs_inventor_confirmation"}
DECISION_STATUSES = {"pending", "approved", "rejected", "superseded"}
EVIDENCE_TYPES = {"source", "tool_execution", "ai_analysis", "human_review", "deliverable"}
DIRS = ("00_input", "01_baseline", "02_work", "03_evidence", "04_review", "05_delivery", "06_history")

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

def read_json(path, default=None):
    if not path.exists(): return default
    with path.open(encoding="utf-8") as f: return json.load(f)

def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="."+path.name+".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False, sort_keys=True, indent=2); f.write("\n"); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        try: os.unlink(tmp)
        except OSError: pass
        raise

def event(root, kind, payload):
    item = {"event_id": uuid.uuid4().hex,
            "timestamp": now(), "event_type": kind, "payload": payload}
    p = root/"06_history"/"events.jsonl"; p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(item, ensure_ascii=False, sort_keys=True)+"\n"); f.flush(); os.fsync(f.fileno())

def validate(root):
    errors=[]
    try: case=read_json(root/"case.json")
    except (OSError, json.JSONDecodeError) as e: return [f"case.json 无法读取：{e}"]
    if not isinstance(case, dict): return ["case.json 必须是 JSON 对象"]
    required=("case_id","schema_version","created_at","application_type","technical_domains","workflow_mode","baseline_version","legal_context")
    errors += [f"case.json 缺少字段：{k}" for k in required if k not in case]
    if case.get("schema_version") != SCHEMA_VERSION: errors.append("schema_version 不受支持")
    if case.get("application_type") not in APPLICATION_TYPES: errors.append("application_type 无效")
    domains=case.get("technical_domains")
    if not isinstance(domains,list) or not domains or not all(isinstance(x,str) and x.strip() for x in domains): errors.append("technical_domains 必须是非空字符串数组")
    if case.get("workflow_mode") not in WORKFLOW_MODES: errors.append("workflow_mode 无效")
    if case.get("technical_form") not in TECHNICAL_FORMS: errors.append("technical_form 无效")
    for filename, allowed in (("01_baseline/facts.json", FACT_STATUSES), ("04_review/decisions.json", DECISION_STATUSES), ("03_evidence/evidence.json", None)):
        try: rows=read_json(root/filename, [])
        except (OSError,json.JSONDecodeError) as e: errors.append(f"{filename} 无法读取：{e}"); continue
        if not isinstance(rows,list): errors.append(f"{filename} 必须是数组"); continue
        ids=set()
        for i,row in enumerate(rows):
            if not isinstance(row,dict): errors.append(f"{filename}[{i}] 必须是对象"); continue
            id_key="fact_id" if "facts" in filename else "decision_id" if "decisions" in filename else "evidence_id"
            rid=row.get(id_key)
            if not rid or rid in ids: errors.append(f"{filename}[{i}] {id_key} 缺失或重复")
            ids.add(rid)
            if allowed is not None and row.get("status") not in allowed: errors.append(f"{filename}[{i}] 状态无效")
            if "facts" in filename:
                if row.get("status")=="confirmed" and (not row.get("confirmed_by") or not row.get("source_refs")): errors.append(f"facts[{i}] confirmed 必须有确认人和来源")
            if "evidence" in filename:
                if not isinstance(row.get("sha256"),str) or len(row["sha256"])!=64: errors.append(f"evidence[{i}] SHA-256 无效")
    try: traces=read_json(root/"01_baseline/disclosure-traces.json",[])
    except (OSError,json.JSONDecodeError) as e: errors.append(f"disclosure-traces.json 无法读取：{e}"); traces=[]
    if not isinstance(traces,list): errors.append("disclosure-traces.json 必须是数组")
    else:
        trace_ids=set()
        for i,t in enumerate(traces):
            if not isinstance(t,dict): errors.append(f"disclosure-traces[{i}] 必须是对象"); continue
            tid=t.get("trace_id")
            if not tid or tid in trace_ids: errors.append(f"disclosure-traces[{i}] trace_id 缺失或重复")
            trace_ids.add(tid)
            if (not t.get("target_refs") or (t.get("support_assessment")!="unsupported" and not t.get("source_refs"))): errors.append(f"disclosure-traces[{i}] 必须有 target_refs；除 unsupported 外还必须有 source_refs")
            if t.get("support_assessment") not in TRACE_SUPPORT: errors.append(f"disclosure-traces[{i}] support_assessment 无效")
            if t.get("review_status") not in TRACE_REVIEW: errors.append(f"disclosure-traces[{i}] review_status 无效")
            if t.get("review_status")=="accepted" and t.get("support_assessment") in {"unsupported","pending"}: errors.append(f"disclosure-traces[{i}] 不支持或待确认内容不能标记 accepted")
            if t.get("review_status")=="accepted" and t.get("support_assessment")=="derived" and not t.get("derivation_note"): errors.append(f"disclosure-traces[{i}] 推导特征 accepted 必须保留推导依据")
    return errors

def init(a):
    # DEF-005: 缺少技术领域时拒绝建案，避免生成先天 validate 失败的空 domains 案卷
    if not a.technical_domain:
        print("ERROR: 建案至少需要 --technical-domain 一项",file=sys.stderr); return 2
    root=Path(a.directory).expanduser().resolve()
    if root.exists() and any(root.iterdir()): print("ERROR: 目标目录非空",file=sys.stderr); return 2
    root.mkdir(parents=True,exist_ok=True)
    for d in DIRS: (root/d).mkdir(exist_ok=True)
    case={"case_id":a.case_id,"schema_version":SCHEMA_VERSION,"created_at":now(),"application_type":a.application_type,
          "technical_domains":a.technical_domain,"technical_form":a.technical_form,"workflow_mode":a.workflow_mode,
          "baseline_version":"1.0.0","legal_context":{"jurisdiction":a.jurisdiction,"filing_date":None,"priority_date":None,"rules_snapshot_id":None,"last_verified_at":None}}
    write_json(root/"case.json",case)
    write_json(root/"01_baseline/facts.json",[]); write_json(root/"01_baseline/disclosure-traces.json",[]); write_json(root/"03_evidence/evidence.json",[]); write_json(root/"04_review/decisions.json",[])
    event(root,"case.initialized",{"case_id":a.case_id,"schema_version":SCHEMA_VERSION})
    print(f"PASS: 案件工作区已创建：{root}"); return 0

def add_fact(a):
    root=Path(a.case_dir).resolve(); p=root/"01_baseline/facts.json"; rows=read_json(p,[])
    if any(x.get("fact_id")==a.fact_id for x in rows): print("ERROR: fact_id 已存在",file=sys.stderr); return 2
    rows.append({"fact_id":a.fact_id,"statement":a.statement,"status":"unverified","source_refs":a.source_ref or [],
                 "origin_kind":a.origin_kind,"created_at":now(),"confirmed_by":None,"conflict_refs":[]})
    write_json(p,rows); event(root,"fact.created",{"fact_id":a.fact_id,"status":"unverified"})
    print(f"PASS: 已登记事实 {a.fact_id}（unverified）"); return 0

def fact_conflict(a):
    root=Path(a.case_dir).resolve(); p=root/"01_baseline/facts.json"; rows=read_json(p,[]); found=False
    for x in rows:
        if x.get("fact_id")==a.fact_id: x.update(status="conflicted",conflict_refs=a.conflict_ref,conflicted_at=now()); found=True
    if not found: print("ERROR: 未找到事实",file=sys.stderr); return 2
    write_json(p,rows); event(root,"fact.conflicted",{"fact_id":a.fact_id,"conflict_refs":a.conflict_ref})
    print(f"BLOCKED: 事实 {a.fact_id} 已标记冲突"); return 0

def fact_confirm(a):
    root=Path(a.case_dir).resolve(); p=root/"01_baseline/facts.json"; rows=read_json(p,[]); found=False
    for x in rows:
        if x.get("fact_id")==a.fact_id:
            if x.get("status")=="conflicted": print("ERROR: 冲突事实须先解决",file=sys.stderr); return 2
            if not x.get("source_refs"): print("ERROR: 确认事实必须提供来源引用",file=sys.stderr); return 2
            x.update(status="confirmed",confirmed_by=a.confirmed_by,confirmed_at=now()); found=True
    if not found: print("ERROR: 未找到事实",file=sys.stderr); return 2
    write_json(p,rows); event(root,"fact.confirmed",{"fact_id":a.fact_id,"confirmed_by":a.confirmed_by})
    print(f"PASS: 已确认事实 {a.fact_id}"); return 0

def fact_resolve(a):
    root=Path(a.case_dir).resolve(); p=root/"01_baseline/facts.json"; rows=read_json(p,[]); found=False
    for x in rows:
        if x.get("fact_id")==a.fact_id:
            if x.get("status")!="conflicted": print("ERROR: 事实并非 conflicted",file=sys.stderr); return 2
            if a.status=="confirmed" and (not a.confirmed_by or not a.source_ref): print("ERROR: 确认冲突事实必须提供确认人和来源",file=sys.stderr); return 2
            x.update(status=a.status,conflict_resolution=a.resolution,conflict_resolved_by=a.confirmed_by,conflict_resolved_at=now())
            if a.source_ref: x["source_refs"]=a.source_ref
            if a.status=="confirmed": x.update(confirmed_by=a.confirmed_by,confirmed_at=now())
            found=True
    if not found: print("ERROR: 未找到事实",file=sys.stderr); return 2
    write_json(p,rows); event(root,"fact.conflict_resolved",{"fact_id":a.fact_id,"status":a.status})
    print(f"PASS: 冲突事实已处理为 {a.status}"); return 0

def decision_add(a):
    root=Path(a.case_dir).resolve(); p=root/"04_review/decisions.json"; rows=read_json(p,[])
    if any(x.get("decision_id")==a.decision_id for x in rows): print("ERROR: decision_id 已存在",file=sys.stderr); return 2
    rows.append({"decision_id":a.decision_id,"question":a.question,"impact_scope":a.impact_scope,"options":a.option,
                 "recommended_option":a.recommended_option,"risk_if_unresolved":a.risk,"status":"pending","decision_maker":None,"created_at":now(),"resolved_at":None})
    write_json(p,rows); event(root,"decision.created",{"decision_id":a.decision_id}); print("PASS: 待决事项已登记"); return 0

def decision_resolve(a):
    root=Path(a.case_dir).resolve(); p=root/"04_review/decisions.json"; rows=read_json(p,[]); found=False
    for x in rows:
        if x.get("decision_id")==a.decision_id: x.update(status=a.status,decision_maker=a.decision_maker,resolution=a.resolution,resolved_at=now()); found=True
    if not found: print("ERROR: 未找到决策",file=sys.stderr); return 2
    write_json(p,rows); event(root,"decision.resolved",{"decision_id":a.decision_id,"status":a.status}); print("PASS: 决策已更新"); return 0

def evidence_add(a):
    root=Path(a.case_dir).resolve(); p=root/"03_evidence/evidence.json"; rows=read_json(p,[])
    if any(x.get("evidence_id")==a.evidence_id for x in rows): print("ERROR: evidence_id 已存在",file=sys.stderr); return 2
    src=Path(a.source_file).expanduser().resolve()
    if not src.is_file(): print("ERROR: 证据文件不存在",file=sys.stderr); return 2
    try: rel=src.relative_to(root).as_posix()
    except ValueError: print("ERROR: 证据文件必须位于案件目录内",file=sys.stderr); return 2
    if a.evidence_type=="tool_execution" and not (a.tool_name and a.tool_version): print("ERROR: tool_execution 必须提供工具名和版本",file=sys.stderr); return 2
    digest=hashlib.sha256(src.read_bytes()).hexdigest()
    rows.append({"evidence_id":a.evidence_id,"evidence_type":a.evidence_type,"source_ref":rel,"sha256":digest,"producer":a.producer,
                 "tool_name":a.tool_name,"tool_version":a.tool_version,"verification_level":a.verification_level,"created_at":now(),"limitations":a.limitation})
    write_json(p,rows); event(root,"evidence.registered",{"evidence_id":a.evidence_id,"sha256":digest})
    print(f"PASS: 证据已登记 SHA-256={digest}（哈希不证明内容真实）"); return 0

def trace_add(a):
    root=Path(a.case_dir).resolve(); p=root/"01_baseline/disclosure-traces.json"; rows=read_json(p,[])
    if any(x.get("trace_id")==a.trace_id for x in rows): print("ERROR: trace_id 已存在",file=sys.stderr); return 2
    # unsupported 特征按定义无披露来源，允许缺省 source_ref；其余类型必须有来源与目标
    if not a.target_ref or (a.support_assessment != "unsupported" and not a.source_ref):
        print("ERROR: 披露追踪必须有目标引用；除 unsupported 外还必须有来源引用",file=sys.stderr); return 2
    rows.append({"trace_id":a.trace_id,"feature_id":a.feature_id,"feature_text":a.feature_text,
                 "source_refs":a.source_ref,"target_refs":a.target_ref,"derivation_note":a.derivation_note,
                 "support_assessment":a.support_assessment,"review_status":"not_reviewed","reviewer":None,"reviewed_at":None})
    write_json(p,rows); event(root,"disclosure_trace.created",{"trace_id":a.trace_id,"feature_id":a.feature_id})
    print("PASS: 披露追踪已登记；尚未代表支持关系通过"); return 0

def trace_review(a):
    root=Path(a.case_dir).resolve(); p=root/"01_baseline/disclosure-traces.json"; rows=read_json(p,[]); found=False
    for x in rows:
        if x.get("trace_id")==a.trace_id:
            if a.review_status=="accepted" and x.get("support_assessment") in {"unsupported","pending"}:
                print("ERROR: unsupported/pending 支持关系不能标记 accepted",file=sys.stderr); return 2
            if a.review_status=="accepted" and x.get("support_assessment")=="derived" and not x.get("derivation_note"):
                print("ERROR: 推导特征必须提供 derivation_note",file=sys.stderr); return 2
            x.update(review_status=a.review_status,reviewer=a.reviewer,reviewed_at=now()); found=True
    if not found: print("ERROR: 未找到 trace_id",file=sys.stderr); return 2
    write_json(p,rows); event(root,"disclosure_trace.reviewed",{"trace_id":a.trace_id,"review_status":a.review_status,"reviewer":a.reviewer})
    print(f"PASS: 披露追踪复核状态已更新为 {a.review_status}"); return 0
def snapshot(a):
    root=Path(a.case_dir).resolve(); errors=validate(root)
    if errors:
        print("BLOCKED: 案件结构校验失败",file=sys.stderr)
        for e in errors: print("- "+e,file=sys.stderr)
        return 2
    files=[]
    for p in sorted(root.rglob("*")):
        if p.is_symlink():
            print(f"ERROR: 快照拒绝符号链接：{p.relative_to(root)}",file=sys.stderr); return 2
        if not p.is_file(): continue
        rel=p.relative_to(root).as_posix()
        if rel.startswith("06_history/snapshots/") or rel.endswith((".tmp",".lock")): continue
        data=p.read_bytes(); files.append({"path":rel,"sha256":hashlib.sha256(data).hexdigest(),"size_bytes":len(data)})
    sid="snap-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out=root/"06_history/snapshots"/(sid+".json")
    if out.exists(): sid += "-"+str(os.getpid()); out=out.with_name(sid+".json")
    write_json(out,{"snapshot_id":sid,"created_at":now(),"case_id":read_json(root/"case.json")["case_id"],"schema_version":SCHEMA_VERSION,"files":files})
    event(root,"case.snapshot_created",{"snapshot_id":sid,"file_count":len(files)})
    print(f"PASS: 快照清单已创建 {out.relative_to(root)}（不是备份）"); return 0

def validate_cmd(a):
    errors=validate(Path(a.case_dir).resolve())
    if errors:
        print("FAIL: 案件数据无效")
        for e in errors: print("- "+e)
        return 1
    print("PASS: 元数据结构有效；不代表技术事实或法律结论已核验"); return 0

def parser():
    p=argparse.ArgumentParser(description="Spec Writing V2 case metadata ledger (single-user; metadata only)")
    s=p.add_subparsers(dest="cmd",required=True)
    x=s.add_parser("init"); x.add_argument("directory"); x.add_argument("--case-id",required=True); x.add_argument("--application-type",choices=sorted(APPLICATION_TYPES),default="undetermined")
    x.add_argument("--technical-domain",action="append",default=[]); x.add_argument("--technical-form",choices=sorted(TECHNICAL_FORMS),default="other")
    x.add_argument("--workflow-mode",choices=sorted(WORKFLOW_MODES),default="new_application"); x.add_argument("--jurisdiction",default="CN"); x.set_defaults(fn=init)
    x=s.add_parser("validate"); x.add_argument("case_dir"); x.set_defaults(fn=validate_cmd)
    x=s.add_parser("snapshot"); x.add_argument("case_dir"); x.set_defaults(fn=snapshot)
    x=s.add_parser("trace-add"); x.add_argument("case_dir"); x.add_argument("--trace-id",required=True); x.add_argument("--feature-id",required=True); x.add_argument("--feature-text",required=True); x.add_argument("--source-ref",action="append",default=[]); x.add_argument("--target-ref",action="append",default=[]); x.add_argument("--support-assessment",choices=sorted(TRACE_SUPPORT),default="pending"); x.add_argument("--derivation-note"); x.set_defaults(fn=trace_add)
    x=s.add_parser("trace-review"); x.add_argument("case_dir"); x.add_argument("--trace-id",required=True); x.add_argument("--review-status",choices=sorted(TRACE_REVIEW-{"not_reviewed"}),required=True); x.add_argument("--reviewer",required=True); x.set_defaults(fn=trace_review)
    x=s.add_parser("fact-add"); x.add_argument("case_dir"); x.add_argument("--fact-id",required=True); x.add_argument("--statement",required=True); x.add_argument("--source-ref",action="append",default=[]); x.add_argument("--origin-kind",choices=["source","human_confirmed","derived","ai_inference"],default="source"); x.set_defaults(fn=add_fact)
    x=s.add_parser("fact-confirm"); x.add_argument("case_dir"); x.add_argument("--fact-id",required=True); x.add_argument("--confirmed-by",required=True); x.set_defaults(fn=fact_confirm)
    x=s.add_parser("fact-conflict"); x.add_argument("case_dir"); x.add_argument("--fact-id",required=True); x.add_argument("--conflict-ref",action="append",default=[]); x.set_defaults(fn=fact_conflict)
    x=s.add_parser("fact-resolve-conflict"); x.add_argument("case_dir"); x.add_argument("--fact-id",required=True); x.add_argument("--status",choices=["confirmed","superseded"],required=True); x.add_argument("--resolution",required=True); x.add_argument("--confirmed-by"); x.add_argument("--source-ref",action="append",default=[]); x.set_defaults(fn=fact_resolve)
    x=s.add_parser("decision-add"); x.add_argument("case_dir"); x.add_argument("--decision-id",required=True); x.add_argument("--question",required=True); x.add_argument("--impact-scope",action="append",default=[]); x.add_argument("--option",action="append",default=[]); x.add_argument("--recommended-option"); x.add_argument("--risk",default="待评估"); x.set_defaults(fn=decision_add)
    x=s.add_parser("decision-resolve"); x.add_argument("case_dir"); x.add_argument("--decision-id",required=True); x.add_argument("--status",choices=["approved","rejected","superseded"],required=True); x.add_argument("--decision-maker",required=True); x.add_argument("--resolution",required=True); x.set_defaults(fn=decision_resolve)
    x=s.add_parser("evidence-add"); x.add_argument("case_dir"); x.add_argument("--evidence-id",required=True); x.add_argument("--evidence-type",choices=sorted(EVIDENCE_TYPES),required=True); x.add_argument("--source-file",required=True); x.add_argument("--producer",required=True); x.add_argument("--tool-name"); x.add_argument("--tool-version"); x.add_argument("--verification-level",choices=["source","automated","ai_reviewed","human_reviewed"],default="source"); x.add_argument("--limitation",action="append",default=[]); x.set_defaults(fn=evidence_add)
    return p

if __name__=="__main__":
    args=parser().parse_args()
    try: raise SystemExit(args.fn(args))
    except (OSError,json.JSONDecodeError,ValueError) as exc:
        print(f"ERROR: {exc}",file=sys.stderr); raise SystemExit(2)
