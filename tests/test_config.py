import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.config import load_config, read_env, validate_config

ROOT = Path(__file__).resolve().parents[1]


class ConfigTests(unittest.TestCase):
    def test_project_configs_and_samples(self):
        for path in (ROOT / "config.yaml", ROOT / "examples/teztecchutkarsh/config.yaml"):
            config = load_config(path, ROOT / "nonexistent.env")
            self.assertTrue(config["notifications"]["enabled"])
            self.assertFalse(config["notifications"]["test_delivery_enabled"])
        example = ROOT / "examples/teztecchutkarsh"
        for config_file, samples_file in (
            ("config.yaml", "sample-submissions.json"),
            ("trainer.config.yaml", "trainer.samples.json"),
            ("admissions.config.yaml", "admissions.samples.json"),
        ):
            config = load_config(example / config_file, ROOT / "nonexistent.env")
            samples = json.loads((example / samples_file).read_text(encoding="utf-8"))
            self.assertTrue(samples)
            for sample in samples:
                for field in config["fields"].values():
                    self.assertIn(field["source"], sample)
                    if "choices" in field:
                        self.assertIn(sample[field["source"]], field["choices"])

    def test_environment_precedence_and_expansion(self):
        with tempfile.TemporaryDirectory() as directory:
            env = Path(directory) / ".env"
            env.write_text("GOOGLE_SHEET_ID=local\n", encoding="utf-8")
            with patch.dict("os.environ", {"GOOGLE_SHEET_ID": "process"}, clear=True):
                self.assertEqual(read_env(env)["GOOGLE_SHEET_ID"], "process")
                config = load_config(ROOT / "config.yaml", env)
                self.assertEqual(config["storage"]["sheets"]["spreadsheet_id"], "process")

    def test_teztecchutkarsh_markup_requirements(self):
        base = ROOT / "examples/teztecchutkarsh"
        expected = {
            "config.yaml": ("770", {"student-name", "student-email", "student-phone", "student-course"}),
            "trainer.config.yaml": ("771", {"trainer-name", "trainer-email", "trainer-phone", "trainer-experience"}),
            "admissions.config.yaml": ("772", {"email-135"}),
        }
        for filename, (form_id, required) in expected.items():
            with self.subTest(form=filename):
                config = load_config(base / filename, ROOT / "nonexistent.env")
                self.assertEqual(config["site"]["contact_form_7_id"], form_id)
                self.assertEqual(
                    {field["source"] for field in config["fields"].values() if field["required"]},
                    required,
                )

    def test_invalid_config_rejected(self):
        config = load_config(ROOT / "config.yaml", ROOT / "nonexistent.env")
        config["fields"]["email"]["type"] = "unknown"
        with self.assertRaises(ValueError):
            validate_config(config)

    def test_invalid_env_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            env = Path(directory) / ".env"
            env.write_text("invalid entry", encoding="utf-8")
            with self.assertRaises(ValueError):
                read_env(env)


if __name__ == "__main__":
    unittest.main()
