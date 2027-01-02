# -*- coding: utf-8 -*-
"""Phase D minimal-capability tests: task engine / quality gates / change impact."""
import hashlib, json, subprocess, sys, tempfile, unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "tools"
PY = sys.executable


def run(*argv):
    return subprocess.run([PY, *argv], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def make_case(root: Path, case_id="C-2027-0001"):
    (root / "01_inputs").mkdir(parents=True)
    (root / "02_work").mkdir()
    (root / "03_evidence").mkdir()
    (root / "04_review").mkdir()
    (root / "06_history").mkdir()
    (root / "case.json").write_text(json.dumps(
        {"case_id": case_id, "title": "测试案", "stage": "E", "version": "1.0.0"}, ensure_ascii=False), encoding="utf-8")
    (root / "03_evidence" / "evidence.json").write_text("[]", encoding="utf-8")
    art = root / "01_inputs" / "claims.md"
    art.write_text("权利要求正文", encoding="utf-8")
    return root, art


def sha_of(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


class TaskEngineTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="te-"))
        self.root, self.art = make_case(self.root)
        self.sha = sha_of(self.art)

    def te(self, *argv):
        return run(str(TOOLS / "task_engine.py"), *argv)

    def test_add_cycle_rejected(self):
        r = self.te("add", str(self.root), "--task-id", "T1", "--stage", "E")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.te("add", str(self.root), "--task-id", "T2", "--stage", "E", "--depends-on", "T3")
        self.assertEqual(r.returncode, 2)  # 依赖不存在
        r = self.te("add", str(self.root), "--task-id", "T3", "--stage", "E", "--depends-on", "T1", "--depends-on", "T2")
        self.assertEqual(r.returncode, 2)  # 前向引用依赖同样被拒
        self.assertIn("不存在", r.stderr)
        self.assertEqual(r.returncode, 2)

    def test_start_blocked_until_deps_completed(self):
        self.te("add", str(self.root), "--task-id", "T1", "--stage", "E")
        self.te("add", str(self.root), "--task-id", "T2", "--stage", "E", "--depends-on", "T1",
                "--input", f"01_inputs/claims.md={self.sha}")
        r = self.te("start", str(self.root), "--task-id", "T2")
        self.assertEqual(r.returncode, 2)
        self.assertIn("未完成", r.stderr)
        self.te("start", str(self.root), "--task-id", "T1")
        self.te("complete", str(self.root), "--task-id", "T1")
        r = self.te("start", str(self.root), "--task-id", "T2")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_stale_manifest_blocks_start(self):
        self.te("add", str(self.root), "--task-id", "T1", "--stage", "E",
                "--input", f"01_inputs/claims.md={'a' * 64}")
        r = self.te("start", str(self.root), "--task-id", "T1")
        self.assertEqual(r.returncode, 2)
        self.assertIn("BLOCKED", r.stderr)
        self.assertIn("blocked", self.te("list", str(self.root)).stdout)

    def test_stale_propagation_and_recover(self):
        self.te("add", str(self.root), "--task-id", "T1", "--stage", "E")
        self.te("add", str(self.root), "--task-id", "T2", "--stage", "E", "--depends-on", "T1",
                "--input", f"01_inputs/claims.md={self.sha}")
        self.te("start", str(self.root), "--task-id", "T1"); self.te("complete", str(self.root), "--task-id", "T1")
        self.te("start", str(self.root), "--task-id", "T2"); self.te("complete", str(self.root), "--task-id", "T2")
        # T1 重跑 → T2 应转为 blocked（结果过期传播）
        self.te("start", str(self.root), "--task-id", "T1")
        self.te("complete", str(self.root), "--task-id", "T1")
        rows = json.loads((self.root / "02_work" / "tasks.json").read_text(encoding="utf-8"))
        t2 = next(x for x in rows if x["task_id"] == "T2")
        self.assertEqual(t2["status"], "blocked")
        # 人工把 T2 改回 completed，recover 应依据依赖一致性修复
        t2["status"] = "completed"
        # 同时改动工件内容，使 T2 的输入清单 SHA 失配 → recover 应按清单过期转 blocked
        (self.root / "02_work" / "tasks.json").write_text(
            json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        self.art.write_text("权利要求正文（已修订）", encoding="utf-8")
        r = self.te("recover", str(self.root))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("已修复", r.stdout)
        rows = json.loads((self.root / "02_work" / "tasks.json").read_text(encoding="utf-8"))
        self.assertEqual(next(x for x in rows if x["task_id"] == "T2")["status"], "blocked")


class QualityGateTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="qg-"))
        self.root, self.art = make_case(self.root)
        self.qg = lambda *a: run(str(TOOLS / "quality_gate.py"), *a)

    def test_pass_requires_evidence_registered(self):
        r = self.qg("run", str(self.root), "--gate-id", "G-claims", "--artifact-ref", "01_inputs/claims.md",
                    "--check-id", "claims-format", "--result", "PASS")
        self.assertEqual(r.returncode, 2)
        self.assertIn("evidence", r.stderr.lower())
        ev = self.root / "03_evidence" / "evidence.json"
        ev.write_text(json.dumps([{"evidence_id": "EV-1", "kind": "screenshot", "note": "截图"}],
                                 ensure_ascii=False), encoding="utf-8")
        r = self.qg("run", str(self.root), "--gate-id", "G-claims", "--artifact-ref", "01_inputs/claims.md",
                    "--check-id", "claims-format", "--result", "PASS", "--evidence-ref", "EV-1")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_fail_requires_finding(self):
        r = self.qg("run", str(self.root), "--gate-id", "G-2", "--artifact-ref", "x.md",
                    "--check-id", "c", "--result", "FAIL")
        self.assertEqual(r.returncode, 2)
        self.assertIn("finding", r.stderr.lower())

    def test_final_gate_aggregation(self):
        (self.root / "03_evidence" / "evidence.json").write_text(
            json.dumps([{"evidence_id": "EV-1", "kind": "screenshot", "note": "G-1 证据"}], ensure_ascii=False),
            encoding="utf-8")
        for gid, res in [("G-1", "PASS"), ("G-2", "FAIL")]:
            self.qg("run", str(self.root), "--gate-id", gid, "--artifact-ref", "a.md",
                    "--check-id", "c", "--result", res,
                    *(["--evidence-ref", "EV-1"] if res == "PASS" else ["--finding", "发现A"]))
        r = self.qg("final", str(self.root), "--gate-id", "G-final")
        self.assertEqual(r.returncode, 1)
        self.assertIn("G-2: FAIL", r.stderr)
        self.qg("run", str(self.root), "--gate-id", "G-3", "--artifact-ref", "a.md",
                "--check-id", "c", "--result", "BLOCKED", "--finding", "缺材料")
        (self.root / "03_evidence" / "evidence.json").write_text(
            json.dumps([{"evidence_id": "EV-x", "kind": "screenshot", "note": "重跑证据"}], ensure_ascii=False),
            encoding="utf-8")
        self.qg("run", str(self.root), "--gate-id", "G-2", "--artifact-ref", "a.md",
                "--check-id", "c", "--result", "PASS", "--evidence-ref", "EV-x")
        r = self.qg("final", str(self.root), "--gate-id", "G-final")
        self.assertEqual(r.returncode, 2)  # BLOCKED/NOT_RUN ≠ PASS
        self.assertIn("G-3: BLOCKED", r.stderr)

    def test_waive_requires_fields(self):
        r = self.qg("run", str(self.root), "--gate-id", "G-w", "--artifact-ref", "a.md",
                    "--check-id", "c", "--result", "WAIVED", "--approver", "验收人")
        self.assertEqual(r.returncode, 2)
        r = self.qg("run", str(self.root), "--gate-id", "G-w", "--artifact-ref", "a.md",
                    "--check-id", "c", "--result", "WAIVED",
                    "--approver", "验收人", "--reason", "示例环境无WPS", "--scope", "OMML渲染项")
        self.assertEqual(r.returncode, 0, r.stderr)


class ChangeImpactTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="ci-"))
        self.root, self.art = make_case(self.root)
        self.ci = lambda *a: run(str(TOOLS / "change_impact.py"), *a)
        self.te = lambda *a: run(str(TOOLS / "task_engine.py"), *a)
        self.qg = lambda *a: run(str(TOOLS / "quality_gate.py"), *a)

    def test_claim_scope_requires_approval(self):
        r = self.ci("record", str(self.root), "--change-id", "CH-1", "--change-type", "claim_scope",
                    "--source-version", "1.0.0", "--target-version", "1.1.0", "--changed-ref", "01_inputs/claims.md")
        self.assertEqual(r.returncode, 2)
        self.assertIn("approval", r.stderr.lower())
        r = self.ci("record", str(self.root), "--change-id", "CH-1", "--change-type", "claim_scope",
                    "--source-version", "1.0.0", "--target-version", "1.1.0", "--changed-ref", "01_inputs/claims.md",
                    "--approval-ref", "APPROVAL-7")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_editorial_no_revalidation(self):
        self.ci("record", str(self.root), "--change-id", "CH-e", "--change-type", "editorial",
                "--source-version", "1.0.0", "--target-version", "1.0.1", "--changed-ref", "01_inputs/claims.md")
        r = self.ci("pending", str(self.root))
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("CH-e", r.stdout)

    def test_impact_and_revalidation_gate(self):
        # 先有已通过闸门与已完成任务，再登记变更 → 二者都应被列入需重跑
        self.te("add", str(self.root), "--task-id", "T9", "--stage", "E",
                "--input", f"01_inputs/claims.md={sha_of(self.art)}")
        self.te("start", str(self.root), "--task-id", "T9"); self.te("complete", str(self.root), "--task-id", "T9")
        (self.root / "03_evidence" / "evidence.json").write_text(
            json.dumps([{"evidence_id": "EV-9", "kind": "screenshot", "note": "闸门证据"}], ensure_ascii=False),
            encoding="utf-8")
        self.qg("run", str(self.root), "--gate-id", "G-c", "--artifact-ref", "01_inputs/claims.md",
                "--check-id", "c", "--result", "PASS", "--evidence-ref", "EV-9")
        self.ci("record", str(self.root), "--change-id", "CH-2", "--change-type", "parameter_material",
                "--source-version", "1.0.0", "--target-version", "1.1.0", "--changed-ref", "01_inputs/claims.md",
                "--impact-ref", "04_review/claims-v1.1.md")
        r = self.ci("impact", str(self.root), "--change-id", "CH-2")
        self.assertIn("T9", r.stdout); self.assertIn("G-c", r.stdout)
        r = self.ci("done", str(self.root), "--change-id", "CH-2", "--approver", "复核人")
        self.assertEqual(r.returncode, 2)  # 闸门未重跑，不得宣布复核完成
        self.assertIn("未在变更后重跑", r.stderr)
        self.qg("run", str(self.root), "--gate-id", "G-c", "--artifact-ref", "01_inputs/claims.md",
                "--check-id", "c", "--result", "PASS", "--evidence-ref", "EV-9")
        r = self.ci("done", str(self.root), "--change-id", "CH-2", "--approver", "复核人")
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = json.loads((self.root / "02_work" / "change-records.json").read_text(encoding="utf-8"))
        self.assertEqual(next(x for x in rows if x["change_id"] == "CH-2")["revalidation_status"], "completed")


if __name__ == "__main__":
    unittest.main()
