"""Clean labeled samples, chart label counts and evaluate a classifier."""

import argparse
import json
from collections import Counter
from html import escape
from pathlib import Path

from .classifier import LeadClassifier, validate_classification
from .config import load_config
from .storage import canonical_json, digest


def clean_samples(path, settings):
    cleaned = []
    seen = {}
    for line_number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
            if item["split"] not in ("train", "validation"):
                raise ValueError("Invalid split")
            expected = validate_classification(item["expected"], settings)
            fields = {key: " ".join(str(item["fields"][key]).split())[:10000]
                      for key in settings["input_fields"] if key in item["fields"]
                      and isinstance(item["fields"][key], str)}
            if not any(fields.values()):
                raise ValueError("No classifier input")
            key = digest(fields)
            if key in seen:
                if seen[key] != (expected, item["split"]):
                    raise ValueError("Conflicting label or split for duplicate")
                continue
            seen[key] = (expected, item["split"])
            cleaned.append({"id": key[:12], "split": item["split"], "fields": fields, "expected": expected})
        except Exception as exc:
            raise ValueError(f"Invalid sample at line {line_number}: {type(exc).__name__}") from None
    if not cleaned:
        raise ValueError("No samples")
    return cleaned


def statistics(samples):
    return {
        "count": len(samples),
        "splits": dict(Counter(s["split"] for s in samples)),
        **{label: dict(Counter(s["expected"][label] for s in samples))
           for label in ("type", "priority")},
    }


def chart(stats):
    groups = [(label, name, count) for label in ("type", "priority")
              for name, count in sorted(stats[label].items())]
    height = 65 + 32 * len(groups)
    max_count = max((row[2] for row in groups), default=1)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="650" height="{height}" '
             f'viewBox="0 0 650 {height}">', '<rect width="100%" height="100%" fill="white"/>',
             '<text x="16" y="28" font-size="18" font-family="sans-serif">Sample label counts</text>']
    for i, (label, name, count) in enumerate(groups):
        y = 48 + i * 32
        width = round(300 * count / max_count)
        parts.extend([
            f'<text x="16" y="{y + 16}" font-size="13" font-family="sans-serif">{escape(label + ": " + name)}</text>',
            f'<rect x="245" y="{y}" width="{width}" height="22" fill="#167c80"/>',
            f'<text x="{255 + width}" y="{y + 16}" font-size="13">{count}</text>',
        ])
    return "".join(parts) + "</svg>\n"


def evaluate(samples, classifier, split="validation"):
    validation = [s for s in samples if s["split"] == split]
    if not validation:
        raise ValueError(f"A {split} split is required")
    correct = Counter()
    errors = []
    confusion = {"type": Counter(), "priority": Counter()}
    for sample in validation:
        predicted = classifier.classify(sample["fields"])
        expected = sample["expected"]
        for label in ("type", "priority"):
            correct[label] += predicted[label] == expected[label]
            confusion[label][expected[label] + " -> " + predicted[label]] += 1
        if predicted == expected:
            correct["joint"] += 1
        else:
            errors.append({"id": sample["id"], "expected": expected, "predicted": predicted})
    return {"count": len(validation), "accuracy": {
        label: round(correct[label] / len(validation), 4) for label in ("type", "priority", "joint")
    }, "confusion": {key: dict(value) for key, value in confusion.items()}, "errors": errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--samples", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--live", action="store_true", help="Call the configured OpenAI model, incurring API usage")
    args = parser.parse_args()
    settings = load_config(args.config)["classification"]
    samples = clean_samples(args.samples, settings)
    stats = statistics(samples)
    classifier = LeadClassifier({**settings, "provider": "openai" if args.live else "rules"})
    results = {"provider": "openai" if args.live else "rules",
               "validation": evaluate(samples, classifier)}
    if any(s["split"] == "train" for s in samples):
        results["train"] = evaluate(samples, classifier, "train")
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "cleaned.jsonl").write_text(
        "".join(canonical_json(s) + "\n" for s in samples), encoding="utf-8")
    for name, value in (("statistics.json", stats), ("evaluation.json", results)):
        (args.output / name).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    (args.output / "distribution.svg").write_text(chart(stats), encoding="utf-8")
    print(json.dumps(results["validation"]["accuracy"]))


if __name__ == "__main__":
    main()
