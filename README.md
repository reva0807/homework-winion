# Homework Winion

This repository contains an MVP homework-checking agent designed to plug into an `openclaw` workflow later.

## What it does today

- accepts a Google Docs or Google Slides URL
- accepts multiple screenshot images from one Discord message as one homework bundle
- parses the Google file id from the URL
- loads a matching local fixture
- falls back to the real Google Docs or Slides API when no fixture exists
- normalizes the assignment into a shared document schema
- evaluates the work for completeness and clarity
- returns structured JSON feedback suitable for an agent or UI

## Quick start

Run one of the sample fixtures:

```bash
python3 main.py "https://docs.google.com/document/d/doc-essay-001/edit" --pretty
python3 main.py "https://docs.google.com/presentation/d/slides-solar-001/edit" --pretty
python3 main.py "https://docs.google.com/presentation/d/slides-solar-001/edit" --slide-range 2-3 --pretty
python3 main.py --images /path/to/message-1.png /path/to/message-2.png --pretty
python3 main.py --images /path/to/1.webp /path/to/2.webp /path/to/3.webp --student-pages 1,2 --example-pages 3 --pretty
```

## Real Google access

For live Google Docs or Slides links, provide one of these:

- `GOOGLE_OAUTH_ACCESS_TOKEN=<token>`
- desktop OAuth client credentials at `.codex_secrets/google_oauth_client.json`
- a working `gcloud auth print-access-token`

The code automatically tries fixtures first, then the live Google API.

To use the built-in desktop OAuth flow:

1. Create a Google OAuth client of type `Desktop app`.
2. Save the downloaded JSON to `.codex_secrets/google_oauth_client.json`.
3. Run:

```bash
python3 main.py dummy --login
```

4. Then run your Slides or Docs command as usual:

```bash
python3 main.py "https://docs.google.com/presentation/d/FILE_ID/edit" --slide-range 250-255 --pretty
```

## Project layout

- `main.py`: CLI entrypoint
- `homework_agent/models.py`: shared schemas
- `homework_agent/google_sources.py`: Google URL parsing and temporary fixture loader
- `homework_agent/normalizer.py`: assignment-type inference
- `homework_agent/evaluator.py`: rule-based MVP reviewer
- `homework_agent/screenshot_sources.py`: OCR-based screenshot message ingestion
- `homework_agent/pipeline.py`: end-to-end agent orchestration
- `fixtures/`: sample inputs keyed by Google file id

## Next integration step for openclaw

Replace `FixtureGoogleSource` in `homework_agent/google_sources.py` with a real Google-backed source that:

1. authenticates with Google OAuth
2. fetches file metadata from Drive
3. reads document structure from the Docs or Slides API
4. converts the API response into `NormalizedDocument`

Once that source exists, the rest of the pipeline can stay the same.

## Tests

Run the basic regression tests with:

```bash
python3 -m unittest discover -s tests -v
```
