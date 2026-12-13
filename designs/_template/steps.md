# <Part name> — Reproduction Steps

<One-line summary: what it is + rough bbox, e.g. "Mounting bracket, 80×40×12mm">

Source image: `reference.png`

---

## TL;DR — one tool call

```
1. create_part_studio in the target doc (or pick an existing empty one)
2. build_features  <-  spec.json
```

Paste `documentId` / `workspaceId` / `elementId` into `spec.json`, fire
`build_features`, then `describe_part_studio` to verify.

Last verified run: <date> — <N> features, <N> body/bodies, bbox <x×y×z>mm,
<wall-clock>s. (Keep in sync with the latest `runs.jsonl` entry.)

---

## Feature tree

| # | op | ref | summary |
|---|---|-----|---------|
| 1 | `sketch_rect` | `base` | <plane> plane, <dims> |
| 2 | `extrude` (ref→`base`) | | NEW BLIND <depth>mm |
| … | | | |

---

## Gotchas baked into the spec

<Design-specific quirks discovered while modeling — the reason each non-obvious
choice was made. Examples: boolean-overlap tricks, arc direction flags,
plane/coordinate conventions, THROUGH_ALL substitutions. These are what make the
next run correct on the first try.>

1.
2.

---

## Conventions

- All lengths in mm (bare numbers = mm).
- <plane → world axis mappings used by this spec>

---

## If batch fails — fallback to incremental

If `build_features` halts at `failed_at_index`:

1. Prior features stayed in the Part Studio — inspect what got built.
2. Fix the failing feature in `spec.json` (usual culprits: unsolvable
   constraint, `edgeFilter` matched zero edges, ADD with no volume overlap).
3. Re-run `build_features` with only the suffix (`features[failed_at:]`) on the
   same elementId — earlier features are not recreated.
4. Record the failure + fix in `runs.jsonl`.
