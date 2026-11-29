# AGENTS.md

## Commands

- Setup: `pip install -r requirements-dev.txt` (includes pytest)
- Dev server: `uvicorn app:app --reload --port 8000`
- Tests: `pytest -q`; single file: `pytest test_parser.py`; single test: `pytest test_parser.py::test_name`
- Mini App frontend (`frontend/`, Vite + React + TS): `npm ci --prefix frontend`;
  `npm run dev --prefix frontend` (proxies `/api` to :8000); `npm test --prefix frontend` (Vitest);
  `npm run build --prefix frontend` (typecheck + build into gitignored `webapp/dist/`)
- Rich menu: `python richmenu_deploy.py --dry-run` (validate + print);
  real deploy runs from the "Deploy rich menu" GitHub Actions workflow.
  Regenerate images: `python richmenu/build_images.py <owner-art.png>` (needs Pillow, dev-only)
- No Python lint/formatter config; the frontend typechecks with `tsc --noEmit`

## Architecture

Single flat package (no subdirectories): `app.py` (FastAPI webhook + command dispatch) →
`parser.py` (rule-based Thai parser, no LLM; returns frozen dataclasses; only emits a
transaction when amount and direction can be resolved unambiguously, either explicitly
or through deterministic semantic rules) → `repository.py` (all DB access, scoped per
LINE user ID) → `messages.py` (Thai reply formatting).
`line_api.py` handles signature verification and replies; `database.py`/`models.py`
hold the SQLAlchemy engine and tables.

Mini App: `webapp_auth.py` verifies the LIFF ID token on every `/api/me/*` request
(per-route query allowlists via `owner_with_query`); `webapp_routes.py` serves the
APIs, the SPA shell for `/app/` and the tab paths in `SPA_TABS`, and hashed
files from `webapp/dist/assets`. Pytest uses a stand-in dist (see the `web` fixture),
so backend tests never need a frontend build.
Reads use `ReadOnlySession` (SELECT-only guard). The only writes are the edit form's
`PATCH`/`DELETE /api/me/transactions/{id:int}`: body validated by `webapp_edit.py`
(amount must be a JSON string, category from `taxonomy.categories()` or the row's own),
committed via `database.session_scope()`; other users' and missing ids give the same 404.
Editing or deleting a row drops a pending `confirm_delete` on it. The pencil (✎) on chat cards opens
`/transactions?edit=<id>`, which `Transactions.tsx` turns into `components/EditSheet.tsx`.
After a save opened from a card, the sheet posts `แก้รายการ #<id> แล้ว` as the user via
`liff.sendMessages` (needs the LIFF `chat_message.write` scope in the LINE console);
`app.EDIT_RECEIPT` answers it before any pending-state read with a fresh "แก้ไขสำเร็จ" card.
LINE cannot change a sent card, so both edit paths save what they replaced in
`transactions.edited_from`/`edited_at`, and for `repository.EDIT_DIFF_WINDOW` (10 min) the
"แก้ไขสำเร็จ" card strikes the changed old values through (`flex._replaced_line`).

Chat cards copy the ref bot's layout (`plan/active/ref_gap_audit.md`, memory
`match-the-ref-exactly`): `handle_text_message`/`handle_postback` return `str | Reply`
(`replies.py`: text = altText, optional Flex card and quick replies). `flex.py` builds cards
(pure JSON; visible amounts via `messages.format_amount`). The date line comes from
`messages.format_card_datetime(occurred_on, created_at)` ("1 พ.ย. 2569 22:42"; the time only
when `created_at` falls on that Bangkok day). `postback.py` accepts only `a=del&t=<id>`,
`a=undo&id=<hex32>`, `a=help&t=<topic>` (5 topics) and `a=compose` (rich menu "จด" tile →
`flex.compose_card`); anything else, including `richmenu=…` (keyboard tiles and the card's
[จดเลย] button), is claimed with no reply. Card ✕ calls
`repository.delete_transaction_with_undo` (supersedes any pending action, keeps the
draft). Card replies are cached as JSON in `processed_webhook_events.response_messages`
for redelivery; plain text still replays from `response_text`. Both fields are cleared by
`mark_webhook_replied` once the send succeeds (the row stays for dedupe).
`repository.purge_expired_records` deletes sent events older than 14 days
(`PROCESSED_WEBHOOK_TTL_DAYS`; unsent ones are never deleted) and expired export tokens;
`app.run_retention_purge` calls it at startup and as a webhook background task, at most
hourly per process (conftest keeps it off unless a test opts in). At send time
`_with_help_chips` adds the Help quick replies to any reply without its own chips (except
the "จดเลย" card); quick-reply labels must fit LINE's 20 UTF-16 units. A
reply that started the loading indicator waits until `LOADING_MIN_SECONDS` have passed
(conftest sets it to 0). Artwork: owner PNGs in
`media/` named `pig-<record|edit|delete|restore>.<8 hex>.png`, plus quick-reply icons
`icon-<lock>.<8 hex>.png` (the privacy Help chip), served at `/media/`,
URLs built from `RENDER_EXTERNAL_URL`; cards and chips omit the image when missing. Tests use
`line_fakes.LineRecorder` to capture `reply_text`/`reply_messages`/`start_loading`.

Rich menu (separate from the Render deploy): `richmenu_config.py` is pure data (areas,
actions, aliases `mootoon-page1/2`); `richmenu_deploy.py` publishes it with the
committed `richmenu/page*.jpg`. Message buttons must stay valid parser commands
(`test_richmenu.py` enforces it). Page 2 labels are drawn by Pillow without raqm, so
avoid stacked Thai marks such as "ตั้ง". Page 1's grid tiles open Mini App tabs; its "จด"
tile sends `a=compose`. The webhook ignores the menu's other (`richmenu=…`) postbacks.
Config changes reach users only after the "Deploy rich menu" workflow runs.

Phase 1B stores at most one incomplete transaction per user in
`pending_transactions`. `parser.parse_followup()` safety-checks each new message and
merges structured evidence only; never concatenate draft text with follow-up text.

- Tests and docs live at repo root (`test_*.py`, `PRODUCT_SPEC.md`, `PILOT_TEST.md`) —
  the directory layout in README.md is outdated.

## Critical invariants

- Money is stored as integer satang (`amount_satang`); parse with `Decimal`, never float.
- Webhook: HMAC signature is verified against the raw request body before any DB write;
  every event is deduplicated via `processed_webhook_events`.
- The parser must never guess without sufficient evidence. Direction may be inferred
  from explicit commands or deterministic semantic rules when unambiguous. If amount,
  direction, or other required information cannot be resolved safely, return an
  `UnresolvedCommand` rather than inventing a value.
- Explicit transaction direction takes precedence over semantic inference when the
  explicit command is valid and unambiguous.
- Month boundaries and summaries use Asia/Bangkok; display years are B.E. (+543).
- Pending transactions expire after one hour. Useful mutations refresh `expires_at`
  and increment `version`; invalid/conflicting input and stateless commands do neither.
- Pending-state operations use an immutable draft identity plus version-based optimistic
  concurrency control, and reject expired rows atomically. An OCC loser receives a
  deterministic retry response that is cached with the webhook event and is never
  automatically reinterpreted.

## Database quirks

- No Alembic. `init_db()` runs `create_all` plus hand-rolled column migrations in
  `database.py`. Schema changes must extend that path.
- `postgres://` and `postgresql://` URLs are rewritten to `postgresql+psycopg://`
  in `normalize_database_url`.
- Tests never touch the real DB: they build tmp_path SQLite engines, and webhook tests
  call `configure_database()` + monkeypatch `app_module` attributes (see test_webhook.py).
- Concurrent pending creation is first-successful-create-wins. Insert inside a nested
  savepoint and contain `IntegrityError` so the outer webhook transaction remains usable.
- `ENVIRONMENT=production` makes the app fail at startup if LINE/DB env vars are missing.

## Secrets

- Never commit `.env`, LINE tokens, channel secrets, or `*.db` files (all gitignored).
- `.env.example` contains placeholders only — keep it that way.
- Deploy via Render blueprint (`render.yaml`); env vars are set in Render, not in the repo.
