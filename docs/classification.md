# Lead classification

The storage service classifies each new lead before reserving its Firestore
record. It saves `classification: {"type": ..., "priority": ...}` in the
lead and writes the same object to the sheet's `classification_json` column.
Retries reuse the stored result and row. Concurrent first attempts can make
multiple model calls, but the first reservation determines the saved result.
Classification failures return 503 and can be retried with the same ID.

## Configuration

Set `LLM_API_KEY` in the ignored `.env` or process environment. The default
provider is `openai`, using the Responses API with a strict JSON schema.
Set `classification.model` to a model available to your account that supports
Structured Outputs. The configured types, priorities, defaults and guidance
define the label vocabulary. The Teztecchutkarsh examples use form-specific
types and the generic example uses sales, support and other.

Only fields named in `classification.input_fields` are sent to the model.
The defaults exclude names, email addresses and phone numbers. Free text can
still contain personal information. Review consent and data handling before
enabling live calls. Requests use `store=false`. The provider may have its
own retention policies.

For offline operation, explicitly set `classification.provider` to `rules`.
This uses ordered keyword rules and configured defaults. There is no automatic
fallback from a failed model call.

## Samples and tuning

The synthetic labeled JSONL files in `data/classification/` contain a split,
canonical input fields and expected type and priority. The evaluation command
cleans whitespace, removes exact duplicate inputs, checks labels and writes
statistics, an SVG distribution chart and per-label and joint accuracy.

```powershell
python -m core.classifier_eval --config config.yaml --samples data/classification/example.jsonl --output docs/classification/example
python -m core.classifier_eval --config examples/teztecchutkarsh/config.yaml --samples data/classification/student.jsonl --output docs/classification/student
```

Without `--live`, evaluation uses the rules baseline. Add `--live` to call
the configured model on both train and validation samples. This incurs API
usage and sends the allowed fields to the provider. Trainer and admissions
configs and matching datasets follow the same pattern.

The initial guidance and rules were refined using the synthetic examples,
including negation and explicit time-critical language. The validation examples
also informed tuning, so their scores are development checks. Collect a fresh,
representative, authorized holdout before measuring production accuracy.
Review confusion counts and errors in `evaluation.json` and adjust guidance
or labels with the site owner. Do not commit real submissions or private
evaluation outputs.

## Existing records

Run the storage provision command again for each destination to extend the
sheet header with `classification_json`. It refuses a conflicting column F.
Then inspect and backfill existing records using the matching site config.

```powershell
python -m core.storage_setup config.yaml
python -m core.classification_backfill config.yaml
python -m core.classification_backfill config.yaml --apply
```

The second command reports the number of unclassified records. The final
command calls the configured classifier and updates Firestore and the
reserved sheet rows. It can incur API costs. Retry failures with the same
command and run the storage reconciliation command for pending writes.

See the [Structured Outputs guide](https://platform.openai.com/docs/guides/structured-outputs)
for API details and [storage setup](storage.md) for deployment.
