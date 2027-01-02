#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""spec-writing 随包回归：R5 权利要求项数/编号/引用正反例。

只使用临时文件与标准库；不会读取或改写案件文档。
用法：python scripts/regression.py
退出码：0 全部通过；1 有断言失败。
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "tools" / "spec_audit.py"
TASK_ENGINE = ROOT / "tools" / "task_engine.py"
QUALITY_GATE = ROOT / "tools" / "quality_gate.py"
CHANGE_IMPACT = ROOT / "tools" / "change_impact.py"


def load_audit():
    spec = importlib.util.spec_from_file_location("spec_audit_regression", AUDIT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def claims(n):
    names = ["第一缓冲件", "第二缓冲件", "第三缓冲件", "第四缓冲件", "第五缓冲件",
             "第六缓冲件", "第七缓冲件", "第八缓冲件", "第九缓冲件", "第十缓冲件"]
    out = ["1. 一种测试装置，包括底座。"]
    for i in range(2, n + 1):
        out.append(f"{i}. 根据权利要求1所述的测试装置，其特征在于，还包括{names[i - 2]}。")
    return out


def main():
    mod = load_audit()
    checks = 0

    def expect(name, cond, detail):
        nonlocal checks
        checks += 1
        if not cond:
            raise AssertionError(f"{name}: {detail}")
        print(f"PASS {name}")

    scope = lambda values: list(enumerate(values, 1))
    errs = lambda res: [m for k, m in res if k == "E"]

    res = mod.check_claims(scope(claims(10)))
    expect("十项合规", not errs(res), errs(res))
    res = mod.check_claims(scope(claims(11)))
    expect("超过十项必须失败", any("超过10项上限" in m for m in errs(res)), errs(res))

    bad = claims(3)
    bad[1] = bad[1].replace("2. ", "3. ")
    res = mod.check_claims(scope(bad))
    expect("断号或重号必须失败", any("编号应为" in m for m in errs(res)), errs(res))

    bad = claims(3)
    bad[1] = bad[1].replace("权利要求1", "权利要求2")
    res = mod.check_claims(scope(bad))
    expect("自引必须失败", any("所引项不存在或不是在前项" in m for m in errs(res)), errs(res))

    bad = claims(3)
    bad[1] = bad[1].replace("权利要求1", "权利要求3")
    res = mod.check_claims(scope(bad))
    expect("引用在后项必须失败", any("所引项不存在或不是在前项" in m for m in errs(res)), errs(res))

    res = mod.check_claims(scope(["1. 一种测试装置。", "2. 根据权利要求2所述的测试装置。"]))
    expect("缺项号不掩盖自引错误", any("引用权利要求2" in m for m in errs(res)), errs(res))

    def probe(*lines):
        return [msg for level,msg in mod.check_claims(scope(lines)) if level in ("E","W")]
    one = "1. 一种装置，包括外壳（1）；"
    cont = "外壳（1）内装有安装芯（2）。"
    two = "2. 根据权利要求1所述的装置，所述安装芯（2）上设有密封圈（3）。"
    three = "3. 根据权利要求1所述的装置，杯口设有密封圈（3）。"
    res = probe(one,cont,two)
    expect("多段独权后段引入对象可继承", not res, res)
    res = probe(one,cont,two,three)
    expect("不同分支重复引入同号件提示", any("部件身份" in x for x in res),res)
    res = probe(one,cont,two,three.replace("密封圈（3）","第二密封圈（4）"))
    expect("分名分号通过",not res,res)
    res = probe(one,cont,two,"3. 根据权利要求1所述的装置，所述密封圈（3）抵接杯口。")
    expect("旁支不能提供引用基础",any("引用基础" in x for x in res),res)
    alt = "3. 根据权利要求1或2所述的装置，所述密封圈（3）为环形。"
    res = probe(one,cont,two,alt)
    expect("择一分支分别核对",any("引用基础" in x for x in res),res)
    res = probe(one,cont,two,alt,"4. 根据权利要求1至3任一项所述的装置，具有压板。")
    expect("多项从属禁止直接引用多项从属",any("多项从属" in x for x in res),res)
    res = probe(one,cont,"2. 根据权利要求3的装置，具有压板。")
    expect("省略所述仍检查后引",any("不是在前项" in x for x in res),res)
    # CLI 冒烟：真实调用 spec_audit.py，确认 JSON 可读且十项稿无任何硬错。
    with tempfile.TemporaryDirectory() as td:
        sample = Path(td) / "r5-probe.txt"
        sample.write_text("\n".join(["权利要求书", *claims(10)]), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(AUDIT), str(sample), "--json"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        try:
            payload = json.loads(proc.stdout)
        except Exception as exc:
            raise AssertionError(f"CLI JSON 无法解析: {exc}; stderr={proc.stderr}") from exc
        expect("CLI 十项稿干净退出", proc.returncode == 0 and not payload.get("errors"), payload)
    phase_d_smoke(expect)
    print(f"RESULT: PASS ({checks} 项)")
    return 0


def phase_d_smoke(expect):
    """Phase D 三工具 CLI 冒烟：任务DAG / 质量闸门 / 语义变更影响。详细用例见 tests/test_phase_d.py。"""
    import hashlib
    with tempfile.TemporaryDirectory() as td:
        case = Path(td) / "case"
        for d in ("01_inputs", "02_work", "03_evidence", "04_review", "06_history"):
            (case / d).mkdir(parents=True)
        (case / "case.json").write_text(json.dumps({"case_id": "C-R-1", "title": "回归", "stage": "E",
                                                    "version": "1.0.0"}, ensure_ascii=False), encoding="utf-8")
        art = case / "01_inputs" / "claims.md"
        art.write_text("权利要求正文", encoding="utf-8")
        sha = hashlib.sha256(art.read_bytes()).hexdigest()

        def cli(tool, *argv):
            return subprocess.run([sys.executable, str(tool), *argv],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace")

        r = cli(TASK_ENGINE, "add", str(case), "--task-id", "T1", "--stage", "E",
                "--input", f"01_inputs/claims.md={'z' * 64}")
        r2 = cli(TASK_ENGINE, "start", str(case), "--task-id", "T1")
        expect("任务引擎拒启过期清单", r.returncode == 0 and r2.returncode == 2 and "BLOCKED" in r2.stderr,
               (r.stderr, r2.stderr))
        r = cli(QUALITY_GATE, "run", str(case), "--gate-id", "G-1", "--artifact-ref", "01_inputs/claims.md",
                "--check-id", "c", "--result", "PASS")
        expect("闸门无证据不得 PASS", r.returncode == 2, r.stderr)
        r = cli(CHANGE_IMPACT, "record", str(case), "--change-id", "CH-1", "--change-type", "claim_scope",
                "--source-version", "1.0.0", "--target-version", "1.1.0", "--changed-ref", "01_inputs/claims.md")
        expect("claim_scope 缺审批被拒", r.returncode == 2 and "approval" in r.stderr.lower(), r.stderr)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as exc:
        print(f"FAIL {exc}")
        raise SystemExit(1)
