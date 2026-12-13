# Designs workspace

Drop reference images here and ask Claude to model them in Onshape. Each design
is a self-contained folder that accumulates knowledge across attempts, so every
regeneration is faster and more accurate than the last.

## Per-design folder layout

Create one folder per part, named in kebab-case:

```
designs/
  README.md                <- this file
  _template/               <- copy this to start a new design
    steps.md
    spec.json
    runs.jsonl
  <part-name>/
    reference.png          <- input image(s): drawing, render, or photo
    steps.md               <- GENERATED feature spec + gotchas (the "brain")
    spec.json              <- GENERATED build_features payload
    runs.jsonl             <- run log: calls, time, errors per attempt
```

Supported image formats: `.png`, `.jpg`, `.jpeg`, `.webp`, `.pdf`.

## The three generated artifacts

### `steps.md` — the reproduction spec (improves descriptions)

Human-readable feature tree with the gotchas baked in. This is what makes the
NEXT run good: instead of re-deriving the design from the image, Claude reads
`steps.md` and knows exactly which planes, dimensions, and constraint quirks to
use. Mirrors the format of the repo-root `steps.md` (Resultado example).

### `spec.json` — the `build_features` payload

The ordered feature list that reproduces the part in ONE `build_features` call.
Paste in `documentId` / `workspaceId` / `elementId` and fire.

### `runs.jsonl` — the metrics / fallback log (improves performance)

One JSON line appended per generation attempt. This is the feedback loop: before
regenerating, Claude reads the last run to see what failed and how expensive it
was, then avoids repeating it. Schema:

```json
{
  "run": 3,
  "date": "2026-07-03",
  "outcome": "ok",
  "tool_calls": 4,
  "wall_clock_s": 27.7,
  "features_total": 11,
  "features_built": 11,
  "failed_at_index": null,
  "errors": [],
  "fixes_applied": ["nub bottom moved Z=50 -> Z=45 to avoid BOOLEAN_UNION_NO_OP"],
  "next_iteration_notes": "constraint solver slow on triangle_legs; pre-dimension the arc"
}
```

Field meanings:

- `tool_calls` — how many MCP calls the attempt cost (target: 1 `build_features`
  + 1 `describe_part_studio`). A high count means the run fell back to
  incremental mode — a signal to tighten `spec.json`.
- `wall_clock_s` — end-to-end seconds. Track regressions.
- `failed_at_index` — the `build_features` step that halted, or `null` on success.
- `errors` — Onshape statuses / messages that came back (e.g.
  `BOOLEAN_UNION_NO_OP`, `edgeFilter matched zero edges`).
- `fixes_applied` — what changed since the previous run.
- `next_iteration_notes` — carry-forward guidance for the next attempt.

## Workflow

1. **Drop the image** into a new `designs/<part-name>/` folder (copy `_template/`).
2. **Ask Claude**, e.g. `Model designs/bracket/reference.png in Onshape.`
3. Claude runs the pipeline:
   - `vision-decompose` reads the image → writes/updates `steps.md`.
   - Distills `steps.md` into `spec.json`.
   - Fires `build_features` (one call), then `describe_part_studio` to verify.
   - Appends a record to `runs.jsonl` with calls, time, and any errors.
4. **Compare** the render against the reference. If it's off, Claude edits
   `steps.md` / `spec.json`, notes the fix in `runs.jsonl`, and re-runs — picking
   up from `failed_at_index` when the batch halted partway.

Over successive runs `runs.jsonl` becomes the changelog of what broke and why,
and `steps.md` converges on a first-try-correct spec. Recurring gotchas that
apply to ALL designs (not just one part) should be promoted into the
`skills/onshape/SKILL.md` protocol so every future design benefits.

## Tips for good input

- Include dimensions in the image when you can — undimensioned photos force
  proportional estimates.
- One part per image gives the cleanest decomposition; for assemblies, drop each
  part separately and note the mates.
- Orthographic views (front / top / right) decompose more reliably than a single
  perspective photo.
- If you already know the exact feature list, describe it in text and skip
  vision — `vision-decompose` is only for image input.
