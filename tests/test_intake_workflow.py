import json
import unittest
from pathlib import Path

from core.build_intake import build_workflow
from core.config import load_config

ROOT = Path(__file__).resolve().parents[1]


class WorkflowTests(unittest.TestCase):
    def test_generated_workflows_match_configs(self):
        examples = [
            ("config.yaml", "leads-example", ROOT / "config.yaml"),
            ("teztecchutkarsh-student.json", "teztecchutkarsh-student", ROOT / "examples/teztecchutkarsh/config.yaml"),
            ("teztecchutkarsh-trainer.json", "teztecchutkarsh-trainer", ROOT / "examples/teztecchutkarsh/trainer.config.yaml"),
            ("teztecchutkarsh-admissions.json", "teztecchutkarsh-admissions", ROOT / "examples/teztecchutkarsh/admissions.config.yaml"),
        ]
        for filename, slug, config_path in examples:
            with self.subTest(slug=slug):
                workflow = build_workflow(load_config(config_path, ROOT / "nonexistent.env"), slug)
                stored_name = "intake-example.json" if filename == "config.yaml" else filename
                stored = json.loads((ROOT / "n8n" / stored_name).read_text(encoding="utf-8"))
                self.assertEqual(workflow, stored)
                self.assertEqual(workflow["nodes"][0]["parameters"]["authentication"], "headerAuth")
                self.assertFalse(workflow["active"])

    def test_invalid_path_rejected(self):
        config = load_config(ROOT / "config.yaml", ROOT / "nonexistent.env")
        with self.assertRaises(ValueError):
            build_workflow(config, "../bad")
