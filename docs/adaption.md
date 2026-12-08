# Adaption and FlyTrap

Researched 9 Dec 2026. Nothing below has been run against the live API: it needs an account and an API key, and we have neither yet.

## What Adaption offers a developer today

Sources opened:

- Docs home: https://docs.adaptionlabs.ai
- Getting started: https://docs.adaptionlabs.ai/introduction/getting-started/
- FAQ: https://docs.adaptionlabs.ai/resources/faq/
- Create a dataset: https://docs.adaptionlabs.ai/adaptive-data/create-a-dataset/
- Inference quickstart: https://docs.adaptionlabs.ai/inference-stacks/quickstart/
- Hosted models: https://docs.adaptionlabs.ai/inference-stacks/models/
- Mirrored OpenAPI spec (third party): https://apis.io/apis/adaption/adaption-datasets-api/ (base URL `https://api.prod.adaptionlabs.ai`, `/api/v1/datasets...`)
- Together AI partnership: https://together.ai/blog/announcing-together-ai-and-adaption-partnership

Findings:

- **SDK**: `pip install adaption`, then `from adaption import Adaption; client = Adaption()`. The client reads `ADAPTION_API_KEY` (keys look like `pt_live_...`). A key is created after signing in, under Settings > API keys.
- **Adaptive Data**: upload a tabular or text dataset (`client.datasets.upload_file(...)` for .csv/.json/.jsonl/.parquet), adapt, augment, translate, invent rows, evaluate quality and export. It also takes documents (PDF, HTML, slides). It does **not** take video or image datasets. The FAQ only describes text and document inputs.
- **AutoScientist**: tunes the data mix and training recipe together for language models, then lets you download the fine-tuned model. Its supported-models list is for LLMs, not detectors.
- **Inference Stacks**: hosted models through `client.responses.create(model=..., input=..., instructions=...)`, which returns `response.output_text`. Models include `deepseek-v4-flash` (text, 0.045 input / 0.14 output credits per 1M tokens), `qwen3.5-397b`, `gemma-4-31b-it` and others, some with image input.
- **Free access**: the FAQ mentions a Free plan, but it gives no credit amount, and every call still needs a key. We found no public Arbiter Hacks credit offer. The only sponsor-credit offer we found was for a different event (LovHack).

## What does not fit

Our first idea was to clean the per-camera hard-negative set (`hard_negatives.jsonl`) with Adaptive Data before retraining. It doesn't work. Each line is an event id that points to a blurred video clip, and FlyTrap's detector is a vision model. Adaptive Data and AutoScientist work on text datasets and LLMs. Uploading the JSONL would only send ids and reason codes, which would not improve the detector, so we are not claiming it.

## Chosen integration: ticket summary from structured event data

When a reviewer approves an event, `POST /api/events/{id}/approve` in `api/main.py` creates a ticket. We add one optional step that writes a two-sentence work order for the cleanup crew from the event's **structured fields only**: camera name, zone, onset time, dump type, size estimate, priority and the reviewer note. No clip or still is sent, so no image leaves the server, and the no-identifiable-image rule in the contract still holds. With no key set, the ticket keeps its current template text.

Why this one is real: it uses a documented endpoint (`responses.create`) for a text task that suits a small, cheap model, and anyone with a key can check it in one call.

### Exact steps (requires an Adaption account; not done yet)

1. Sign in at Adaption, go to Settings > API keys, create a key and store it as the env var `ADAPTION_API_KEY`. Never put it in the repo.
2. Add `adaption` to `requirements.txt` and run `C:/dev/venvs/flytrap/Scripts/python.exe -m pip install adaption`.
3. Add `ml/adaption_client.py`, about 15 lines:
   ```python
   import json, logging, os

   def ticket_summary(event: dict) -> str | None:
       """Two-sentence cleanup work order from structured event fields. None if no key or on error."""
       if not os.environ.get("ADAPTION_API_KEY"):
           logging.info("ADAPTION_API_KEY not set; skipping ticket summary")
           return None
       from adaption import Adaption
       fields = {k: event.get(k) for k in ("camera_name", "onset_ts", "dump_type", "size_estimate", "priority", "note")}
       try:
           r = Adaption().responses.create(
               model="deepseek-v4-flash",
               instructions="Write a two-sentence work order for a municipal cleanup crew. Use only the given fields. Do not guess at people or vehicles.",
               input=json.dumps(fields))
           return r.output_text.strip()
       except Exception as e:  # the summary is optional, so it must never block ticket creation
           logging.warning("Adaption summary failed: %s", e)
           return None
   ```
4. Add a test that clears `ADAPTION_API_KEY` with `monkeypatch.delenv` and asserts `ticket_summary({...}) is None`.
5. In `approve()`, call it after the ticket insert and store the result in a nullable `summary` column on `tickets`. The web Tickets list shows it if it is present.
6. Check it once with a real key on one seeded event, and save the event JSON and the response text under `ml/results/adaption_check.json` as evidence.

Steps 3 to 5 were not done in this pass. The brief was to write nothing executable without a key, and the client cannot be checked beyond its no-key path until step 1 is done.

## Devpost "How we built it" sentence

Use this only after step 6 has actually been run:

> When a reviewer approves a dump, FlyTrap sends only the event's structured fields (no video or images) to a small model hosted on Adaption's Inference Stacks, which writes the plain-language work order on the cleanup ticket.

Until then, the honest version is:

> We looked at Adaption's Adaptive Data for our hard-negative set, but it handles text datasets and our detector is a vision model, so we did not use it there. We designed an optional ticket-summary step on Adaption's hosted models, which runs once we have an API key.
