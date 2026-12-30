import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
from openai import OpenAI

from core.classifier import ClassificationError, LeadClassifier
from core.classifier_eval import chart, clean_samples, evaluate, statistics
from core.config import load_config

ROOT = Path(__file__).resolve().parents[1]


class ClassifierTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_config(ROOT / "config.yaml", ROOT / "nonexistent.env")["classification"]

    def test_structured_api_and_allowlist(self):
        client = MagicMock()
        client.responses.create.return_value = SimpleNamespace(output_text='{"type":"sales","priority":"medium"}')
        result = LeadClassifier(self.settings, client).classify({
            "message": "Please quote a plan", "email": "private@example.com", "name": "Private"
        })
        self.assertEqual(result, {"type": "sales", "priority": "medium"})
        args = client.responses.create.call_args.kwargs
        self.assertTrue(args["text"]["format"]["strict"])
        self.assertEqual(json.loads(args["input"])["lead"], {"message": "Please quote a plan"})
        self.assertFalse(args["store"])

    def test_invalid_or_unavailable_model_fails_closed(self):
        client = MagicMock()
        client.responses.create.return_value = SimpleNamespace(output_text='{"type":"unknown","priority":"low"}')
        with self.assertRaises(ClassificationError):
            LeadClassifier(self.settings, client).classify({"message": "Hello"})
        client.responses.create.side_effect = OSError()
        with self.assertRaises(ClassificationError):
            LeadClassifier(self.settings, client).classify({"message": "Hello"})

    def test_sdk_response_contract_without_network(self):
        def respond(request):
            self.assertEqual(request.url.path, "/v1/responses")
            payload = json.loads(request.content)
            self.assertEqual(payload["text"]["format"]["type"], "json_schema")
            return httpx.Response(200, json={
                "id": "resp_test", "object": "response", "status": "completed",
                "output": [{"type": "message", "role": "assistant", "content": [
                    {"type": "output_text", "text": '{"type":"sales","priority":"medium"}', "annotations": []}
                ]}],
            })

        with httpx.Client(transport=httpx.MockTransport(respond)) as http:
            client = OpenAI(api_key="test", http_client=http)
            result = LeadClassifier(self.settings, client).classify({"message": "Please quote"})
        self.assertEqual(result["type"], "sales")

    def test_rules_respect_negation(self):
        classifier = LeadClassifier({**self.settings, "provider": "rules"})
        self.assertEqual(classifier.classify({"message": "No outage. Please send pricing."}),
                         {"type": "sales", "priority": "medium"})

    def test_clean_deduplicate_and_evaluate(self):
        sample = {"split": "validation", "fields": {"message": "  Send  pricing ", "email": "ignored"},
                  "expected": {"type": "sales", "priority": "medium"}}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "samples.jsonl"
            path.write_text((json.dumps(sample) + "\n") * 2, encoding="utf-8")
            samples = clean_samples(path, self.settings)
            self.assertEqual(len(samples), 1)
            self.assertEqual(samples[0]["fields"], {"message": "Send pricing"})
            result = evaluate(samples, LeadClassifier({**self.settings, "provider": "rules"}))
            self.assertEqual(result["accuracy"]["joint"], 1)
            self.assertIn("<svg", chart(statistics(samples)))
