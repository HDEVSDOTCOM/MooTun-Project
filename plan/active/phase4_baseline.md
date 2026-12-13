# MooTun UX Refresh Phase 4 — baseline

Measured on `ui-refresh/phase-4`, branched from a clean `main` at `e076644`, before Phase 4 source changes.

## Test runs

| Command | Result |
| --- | --- |
| `pytest -q` | 1,680 passed, 206 subtests passed, 56 warnings (FastAPI deprecation), 120.95 s |
| `npm test --prefix frontend` | 22/22 test files passed, 192/192 tests passed, 8.54 s (Vitest 5.0.5) |
| `python benchmarks/evaluate_parser.py` | Rules mode, 236 messages, reference date `2026-11-20` (Asia/Bangkok) |

## Rules-mode benchmark

| Metric | Baseline |
| --- | --- |
| Exact match accuracy | 99.15% (234/236) |
| Income direction precision | 100.00% (48/48) |
| Income direction recall | 97.96% (48/49) |
| Expense direction precision | 100.00% (112/112) |
| Expense direction recall | 100.00% (112/112) |
| Category accuracy (direction matched) | 99.38% (159/160) |
| Incomplete handling accuracy | 100.00% (34/34) |
| G5 safe abstention | 100.00% (59/59); **0 false transactions** |
| Mean parse time per message | 0.127 ms (5 repeats; local measurement) |

| Group | Exact / items | Exact % | False transactions | Mean ms |
| --- | --- | --- | --- | --- |
| G1 | 64/65 | 98.46% | 0 | 0.231 |
| G2 | 35/36 | 97.22% | 0 | 0.100 |
| G3 | 42/42 | 100.00% | 0 | 0.144 |
| G4 | 34/34 | 100.00% | 0 | 0.073 |
| G5 | 59/59 | 100.00% | 0 | 0.046 |

Existing misses: `g1-063` (`ซื้อไก่ย่าง 40`) uses `อื่นๆ` instead of `อาหาร`; `g2-036` (`พี่โอนให้ 500`) yields an incomplete command instead of an income transaction in `เงินได้รับ`.

## Phase 4 touchpoints

- `parser.py`: `parse_command` is the rules entry point; `_extract_date` resolves dates in chat. `parse_followup` validates each message independently and merges structured evidence, not message text. `parse_batch` must remain all-or-nothing when a line fails.
- `webapp_edit.py`: `parse_occurred_on` validates ISO dates from `2000-01-01` through Bangkok today; it is distinct from chat date extraction.
- `taxonomy.py`: `CATEGORY_RULES` holds the deterministic taxonomy. Valid explicit direction takes precedence over inferred direction.
- Preserve the critical invariants in `AGENTS.md`: no guessed transactions, Decimal to integer satang, HMAC before DB writes, event deduplication, at most one chat draft per user with expiry and OCC, and channel-bound delete-all.
- See section 8 of `plan/active/ux_refresh_design_brief.md` for the time, keyword, typo, and AI contracts. `PRODUCT_SPEC.md` → `ความเป็นส่วนตัว` describes disclosure and data minimization, internal-only LINE user IDs, deletion, and CSV without user IDs or internal transaction IDs.
