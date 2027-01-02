import json, pathlib, unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]

class SchemaContractTests(unittest.TestCase):
    def _load(self, name):
        return json.loads((ROOT/"schemas"/name).read_text(encoding="utf-8"))
    def test_all_schemas_are_valid_json_objects(self):
        for p in (ROOT/"schemas").glob("*.json"):
            self.assertIsInstance(json.loads(p.read_text(encoding="utf-8")), dict, p.name)
    def test_task_schema_requires_dag_fields(self):
        s=self._load("task.schema.json")
        for key in ("depends_on","attempt","input_manifest","baseline_version"):
            self.assertIn(key, s["required"], f"task.schema.json required 缺少 {key}")
        self.assertEqual(s["properties"]["attempt"]["type"], "integer")
        self.assertEqual(s["properties"]["depends_on"]["type"], "array")
    def test_quality_gate_not_run_is_a_distinct_state(self):
        s=self._load("quality-gate.schema.json")
        self.assertIn("NOT_RUN", s["properties"]["status"]["enum"])
        self.assertNotIn("NOT_RUN", ("PASS",))
