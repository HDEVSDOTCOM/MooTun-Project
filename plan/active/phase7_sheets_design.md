# Phase 7: Google Sheets, design and baseline

Baseline at `03aed47` on `ui-refresh/phase-7`, before any change: `pytest -q` 2,438 passed and 206
subtests; `npm test --prefix frontend` 260 passed in 31 files.

## Facts this design stands on

- Sheets API quota: 300 reads and 300 writes per minute per project, 60 of each per minute per user;
  a service account counts as one user ([limits](https://developers.google.com/workspace/sheets/api/limits)).
  All MooTun users therefore share 60 writes a minute, so one append carries many rows.
- `RAW` values "will not be parsed and will be stored as-is"
  ([ValueInputOption](https://developers.google.com/workspace/sheets/api/reference/rest/v4/ValueInputOption)).
- Vercel Hobby runs a cron once a day, within the hour
  ([usage](https://vercel.com/docs/cron-jobs/usage-and-pricing)).
- Vercel's Python runtime sends its internal "end" after `await app(...)` returns
  ([vc_init.py](https://raw.githubusercontent.com/vercel/vercel/main/python/vercel-runtime/src/vercel_runtime/vc_init.py)),
  and Starlette runs `BackgroundTasks` inside that await. So a background task runs after the
  response and before the request ends. The outbox makes a lost task harmless.

## Modules

| File | Holds | Knows nothing about |
|---|---|---|
| `sheets_api.py` | credentials, access token, REST calls, error kinds, log filter | the database |
| `sheet_store.py` | `sheet_links` and `sheet_outbox` reads and writes | Google |
| `sheet_sync.py` | verify, ledger tab, sending, export (async, joins the two) | HTTP routes |
| `webapp_sheets.py` | `/api/me/sheet*` routes | |

Dependencies: `httpx` (already used) plus `cryptography` for the RS256 signature of the token
request. No Google SDK. `GOOGLE_SERVICE_ACCOUNT_JSON` missing or unreadable hides the feature.

## Link

`sheet_links`: one row per LINE user, `status` = `pending` → `active` ⇄ `error`, or `closed`
(after Delete All, no LINE ID). Several rows may hold the same spreadsheet.

1. `POST /api/me/sheet/link {request_id, sheet_url}`. The bot must be able to add the tab
   `MooTun-verify` (that proves Editor sharing with the bot). An existing tab of ours is reused.
   Returns a 6-letter code (consonants only, so Sheets never turns it into a number), valid 15 minutes.
2. The user types the code into `A1`. Only someone who can edit the sheet can do that.
3. `POST /api/me/sheet/verify {request_id}` counts the attempt first, reads `A1`, refunds the attempt
   if Google was unreachable. The sixth wrong attempt removes the challenge.
4. On a match it prepares the ledger tab, activates the link, then deletes the verify tab.

The verify tab is deleted only when it is ours (fixed help text in A3), holds nothing but A1 and A3, and no
other user's live code points at the same spreadsheet. A user's own tab of that name is refused.

Ledger tab `MooTun`: missing → create with the header; completely empty → write the header; header
equal → use it; anything else → refuse, write nothing, and tell the user. The header is checked again
before every append.

## Sending

- Every function in `repository.py` that changes `transactions` adds one `sheet_outbox` row in the same
  DB transaction, under the owner's write lock: created, edited, deleted, restored. No link = no row.
- Delete All removes the user's link and queue. If the link was active, one `deleted_all` event stays
  on a link row with no LINE ID, is sent once, and is removed within about a day whatever happens.
- Renaming or deleting a category or account does not add rows: the ledger keeps the names as they were
  when each event happened. The export uses the current names.
- After each webhook or Mini App write, a background task sends that user's queue within 1.5 seconds in
  total. The daily cron (`/internal/purge`) sends what is left for everybody within 12 seconds.
- Claim: lock the link row, take the oldest unsent rows, stop if the first is leased or (except for the
  cron) waiting for its backoff, set `leased_until` = now + 5 minutes and `attempts + 1`, commit. Then call
  Google with no DB transaction open. Order inside one link is kept.
- A claim also marks its rows `last_error = "sending"`. Only rows already carrying that mark may be in
  the sheet, so only then is column A read and the keys found there marked sent without writing. A first
  try skips that read (a shared sheet can hold tens of thousands of keys). The mark survives a later
  clean failure, and is what a crash between the append and the commit leaves behind.
- Timeout during the append is ambiguous: the lease is left to run out so nobody retries while Google
  may still be writing. A clear refusal releases the lease.
- Backoff 1 min, 5 min, 30 min, 2 h, 6 h, held by the oldest row. Eight refusals of the data itself, 403/404 or a changed header → link `error`, sending stops,
  new events keep queueing for up to 30 days. A server-side credential problem never marks a link.
- `error` is told once in chat (a second card after the next reply) and once in the Mini App (a banner),
  and stays visible in Settings with [ตรวจสอบอีกครั้ง], which resumes without a new code.
- Sent rows lose their payload at once and are deleted after 14 days.

## Export

`POST /api/me/sheet/export {request_id}` writes the CSV's columns and rows into a new tab
`MooTun export YYYY-MM-DD` (then ` (2)`, ` (3)`), RAW, amounts as numbers. A failure removes the tab.

## Checks

- The response reaches the client before the sheet is written: real uvicorn plus a fake Google, answers in
  0.03 to 0.08 s with Google at 0.2 s a call (row written about 1 s later) and with Google hanging (cut off
  at 1.3 s, row kept in the queue). Not measured on Vercel.
- G4 (real Google, real LINE, two accounts) is **pending**: it needs the owner's service account key.

## Limits

- Exactly once holds unless someone edits or deletes column A of the ledger between a lost answer and the
  retry; then a row can appear twice with the same key.
- Without a new event from the user, a failed row waits for the daily cron.

## Never

Log a sheet ID or URL (httpx's request line included), row contents, the key or a token.
Fail or slow a recording because of Google.
