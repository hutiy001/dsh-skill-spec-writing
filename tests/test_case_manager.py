import importlib.util, json, tempfile, unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("case_manager",ROOT/"tools"/"case_manager.py")
cm=importlib.util.module_from_spec(spec); spec.loader.exec_module(cm)

class CaseManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)/"CASE"
        a=cm.parser().parse_args(["init",str(self.root),"--case-id","CASE","--application-type","utility_model","--technical-domain","mechanical"])
        self.assertEqual(a.fn(a),0)
    def tearDown(self): self.tmp.cleanup()
    def run_cmd(self,args):
        a=cm.parser().parse_args(args); return a.fn(a)
    def test_init_and_validate(self): self.assertEqual(cm.validate(self.root),[])
    def test_init_without_technical_domain_is_rejected(self):
        # DEF-005: 不带技术领域时不得创建先天 validate 失败的案卷
        p=Path(self.tmp.name)/"NO_DOMAIN"
        a=cm.parser().parse_args(["init",str(p),"--case-id","ND","--application-type","utility_model"])
        self.assertEqual(a.fn(a),2)
        self.assertFalse(p.exists())
    def test_fact_requires_source_before_confirmation(self):
        self.run_cmd(["fact-add",str(self.root),"--fact-id","F1","--statement","material"])
        self.assertEqual(self.run_cmd(["fact-confirm",str(self.root),"--fact-id","F1","--confirmed-by","inventor"]),2)
    def test_conflicted_fact_cannot_be_confirmed(self):
        (self.root/"00_input"/"source.txt").write_text("source",encoding="utf-8")
        self.run_cmd(["fact-add",str(self.root),"--fact-id","F1","--statement","material","--source-ref","00_input/source.txt"])
        self.run_cmd(["fact-conflict",str(self.root),"--fact-id","F1","--conflict-ref","F2"])
        self.assertEqual(self.run_cmd(["fact-confirm",str(self.root),"--fact-id","F1","--confirmed-by","inventor"]),2)
    def test_conflict_resolution_requires_human_and_source(self):
        (self.root/"00_input"/"source.txt").write_text("source",encoding="utf-8")
        self.run_cmd(["fact-add",str(self.root),"--fact-id","F1","--statement","material","--source-ref","00_input/source.txt"])
        self.run_cmd(["fact-conflict",str(self.root),"--fact-id","F1"])
        self.assertEqual(self.run_cmd(["fact-resolve-conflict",str(self.root),"--fact-id","F1","--status","confirmed","--resolution","confirmed by inventor"]),2)
        self.assertEqual(self.run_cmd(["fact-resolve-conflict",str(self.root),"--fact-id","F1","--status","confirmed","--resolution","confirmed","--confirmed-by","inventor","--source-ref","00_input/source.txt"]),0)
        self.assertEqual(cm.validate(self.root),[])
    def test_decision_register(self):
        self.run_cmd(["decision-add",str(self.root),"--decision-id","D1","--question","confirm material"])
        self.run_cmd(["decision-resolve",str(self.root),"--decision-id","D1","--status","approved","--decision-maker","inventor","--resolution","approved"])
        row=json.loads((self.root/"04_review"/"decisions.json").read_text(encoding="utf-8"))[0]
        self.assertEqual(row["status"],"approved"); self.assertEqual(row["decision_maker"],"inventor")
    def test_evidence_hash_and_workspace_boundary(self):
        source=self.root/"00_input"/"source.txt"; source.write_text("evidence",encoding="utf-8")
        self.assertEqual(self.run_cmd(["evidence-add",str(self.root),"--evidence-id","E1","--evidence-type","source","--source-file",str(source),"--producer","user"]),0)
        rows=json.loads((self.root/"03_evidence"/"evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(len(rows[0]["sha256"]),64)
        outside=Path(self.tmp.name)/"outside.txt"; outside.write_text("x",encoding="utf-8")
        self.assertEqual(self.run_cmd(["evidence-add",str(self.root),"--evidence-id","E2","--evidence-type","source","--source-file",str(outside),"--producer","user"]),2)
    def test_evidence_missing_file_rejected(self):
        ghost=Path(self.tmp.name)/"ghost.txt"
        self.assertEqual(self.run_cmd(["evidence-add",str(self.root),"--evidence-id","E3","--evidence-type","source","--source-file",str(ghost),"--producer","user"]),2)
        inside_ghost=self.root/"00_input"/"ghost.txt"
        self.assertEqual(self.run_cmd(["evidence-add",str(self.root),"--evidence-id","E4","--evidence-type","source","--source-file",str(inside_ghost),"--producer","user"]),2)
    def test_snapshot_is_manifest_not_backup(self):
        source=self.root/"00_input"/"source.txt"; source.write_text("source",encoding="utf-8")
        self.assertEqual(self.run_cmd(["snapshot",str(self.root)]),0)
        snaps=list((self.root/"06_history"/"snapshots").glob("*.json"))
        self.assertEqual(len(snaps),1)
        data=json.loads(snaps[0].read_text(encoding="utf-8"))
        self.assertTrue(any(x["path"]=="00_input/source.txt" for x in data["files"]))
    def test_disclosure_trace_requires_sources_and_targets(self):
        args=cm.parser().parse_args(["trace-add",str(self.root),"--trace-id","T1","--feature-id","FTR1","--feature-text","止回结构","--source-ref","00_input/disclosure.docx#p2","--target-ref","claims:1","--support-assessment","direct"])
        self.assertEqual(args.fn(args),0)
        args=cm.parser().parse_args(["trace-review",str(self.root),"--trace-id","T1","--review-status","accepted","--reviewer","reviewer"])
        self.assertEqual(args.fn(args),0)
        self.assertEqual(cm.validate(self.root),[])
    def test_unsupported_disclosure_trace_cannot_be_accepted(self):
        args=cm.parser().parse_args(["trace-add",str(self.root),"--trace-id","T2","--feature-id","FTR2","--feature-text","新增特征","--source-ref","source#p1","--target-ref","claims:1","--support-assessment","unsupported"])
        self.assertEqual(args.fn(args),0)
        args=cm.parser().parse_args(["trace-review",str(self.root),"--trace-id","T2","--review-status","accepted","--reviewer","reviewer"])
        self.assertEqual(args.fn(args),2)
    def test_unsupported_trace_without_source_is_registrable(self):
        # DEF-006 回归：unsupported 特征按定义无披露来源，必须允许无 source_ref 登记
        args=cm.parser().parse_args(["trace-add",str(self.root),"--trace-id","T4","--feature-id","FTR4","--feature-text","阻尼比0.08～0.12","--target-ref","spec:emb2","--support-assessment","unsupported"])
        self.assertEqual(args.fn(args),0)
        args=cm.parser().parse_args(["trace-add",str(self.root),"--trace-id","T5","--feature-id","FTR5","--feature-text","无来源的非unsupported特征","--target-ref","claims:1","--support-assessment","direct"])
        self.assertEqual(args.fn(args),2)
        self.assertEqual(cm.validate(self.root),[])
    def test_derived_trace_requires_derivation_note_before_acceptance(self):
        args=cm.parser().parse_args(["trace-add",str(self.root),"--trace-id","T3","--feature-id","FTR3","--feature-text","推导特征","--source-ref","source#p1","--target-ref","claims:1","--support-assessment","derived"])
        self.assertEqual(args.fn(args),0)
        args=cm.parser().parse_args(["trace-review",str(self.root),"--trace-id","T3","--review-status","accepted","--reviewer","reviewer"])
        self.assertEqual(args.fn(args),2)
    def test_invalid_application_type_is_rejected(self):
        data=json.loads((self.root/"case.json").read_text(encoding="utf-8")); data["application_type"]="software_patent"
        cm.write_json(self.root/"case.json",data)
        self.assertTrue(any("application_type" in x for x in cm.validate(self.root)))
    def test_missing_technical_domain_is_rejected(self):
        data=json.loads((self.root/"case.json").read_text(encoding="utf-8")); data["technical_domains"]=[]
        cm.write_json(self.root/"case.json",data)
        self.assertTrue(any("technical_domains" in x for x in cm.validate(self.root)))

if __name__=="__main__": unittest.main(verbosity=2)
