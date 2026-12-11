# Correct once, update every dependent result

A supplier-risk analyst corrects a number copied from the wrong fiscal-year column. Relate traces the correction through the analysis and report, while the original result stays available by digest.

[Cirrus Logic’s FY2025 Form 10-K](https://s21.q4cdn.com/307563939/files/doc_financials/2025/q4/b4a3a88d-24f7-49d1-af85-08506368f8d6.pdf#page=5) reports that Apple represented approximately 89% of FY2025 sales and 87% of FY2024 sales. The demo deliberately mislabels the FY2024 value as FY2025, then corrects it against the filing. This is an analyst correction to a transcription error. Under the illustrative assumption of a 10% decline in Apple-derived sales with other sales fixed, the implied change to total supplier sales moves from −8.7% to −8.9%.

## Run locally

Requires Python 3.12 and uv for the commands below. After installing the pinned Relate SDK, the demo needs no credentials, model calls, or network requests.

```sh
uv run --python 3.12 --with 'relate-db==1.6.0' python demo.py supplier-correction.rl
uv run --python 3.12 --with 'relate-db==1.6.0' python -m unittest -v
```

Copy a checkpoint ID from the JSON output to open the exact saved revision. Reopening reads and verifies the stored artifacts without executing any operators.

```sh
uv run --python 3.12 --with 'relate-db==1.6.0' python demo.py supplier-correction.rl --reopen SHA256
```

## What to show in a demo

1. Show the reported fiscal-year values in the public filing, then open the original −8.7% report.
2. Run the correction. Relate follows the transitive `FEEDS` relationships from the concentration input to the sensitivity and supplier report. It also supplies each operator's immediate dependencies.
3. Show the −8.9% result and the two metadata steps reused from the original checkpoint. Compare against the four-step full recomputation.
4. Reopen both checkpoint digests from the persistent database. Relate stores checkpoint-to-artifact `PINS` relationships, and the reader verifies each payload and the checkpoint digest. The test deliberately changes a stored payload and verifies reopen refuses it.

## Verification and scope

The correction executed two of four operators in this fixture. Full recomputation produced the same outputs. This measures operator calls, with no estimate of wall-clock or human-time savings. The prototype uses public filing facts, an explicitly seeded error, and a manually verified correction. It does not automatically extract a filing or run a production agent. Embedded Relate 1.6.0 handles persistence and graph queries. Python runs the deterministic operators and verification. Codex assisted with implementing the local demo and tests.

[Recorded run](result.json) · [Two-minute demo](https://github.com/johnaffolter/supplier-correction-relate/releases/download/v0.1.0/supplier-correction-demo.mp4)
