# AGENTS.md

## Commands

- Setup: `pip install -r requirements-dev.txt` (includes pytest)
- Dev server: `uvicorn app:app --reload --port 8000`
- Tests: `pytest -q` (run it after frontend changes too: `test_webapp.py` checks the source in `frontend/src`, e.g. no `parseFloat`); single file: `pytest test_parser.py`; single test: `pytest test_parser.py::test_name`
- Mini App frontend (`frontend/`, Vite + React + TS): `npm ci --prefix frontend`;
  `npm run dev --prefix frontend` (proxies `/api` to :8000); `npm test --prefix frontend` (Vitest);
  `npm run build --prefix frontend` (typecheck + build into gitignored `webapp/dist/`)
  With Vite running, open `/app/summary?preview=1` (or any Mini App tab) to skip LIFF and
  read the fake data in `frontend/src/dev/fixtures.ts`, including daily analytics for two months
  and insights (greeting, advice, streak and checklist). Add `&scenario=empty`, `&scenario=new`,
  or `&scenario=full`: no transactions or goal, one transaction and no goal, or sample history
  and a goal with the checklist complete (default), respectively. Preview refuses writes and is
  compiled out of production. `&sheet=new|pending|active|error` picks the state of the Google
  Sheets card in Settings (`error` also shows the Summary notice). Three more switches
  (`src/dev/switches.ts`): `&delay=<0-5000>` waits that many ms before each preview read and
  enabled write; `&write=ok` lets add, edit, delete and savings progress succeed against data in
  memory (a reload forgets it; a date past the fixtures' today is stored as that today);
  `&fail=read` fails every read. No preview request reaches the network.
  For screens that are hard to reach: `&scenario=worst` (nine-digit amounts, 40-character names, 30
  categories), `&screen=connecting|auth|error|down|hidden`, `&write=lost` (every write fails as if its
  answer never came), `&tripfund=1`. `&write=ok` also covers accounts and categories.
- Rich menu: `python richmenu_deploy.py --dry-run` (validate + print);
  real deploy runs from the "Deploy rich menu" GitHub Actions workflow.
  Regenerate images: `python richmenu/build_images.py <owner-art.png>` (needs Pillow, dev-only)
- Chat cards (dev-only): `python card_preview.py` lists every template; `--validate` checks each with
  LINE's `validate/reply` (sends nothing), `--push` sends them to `OWNER_LINE_USER_ID` (uses push
  quota), `--dump <file>` writes the JSON, `--only <prefix>` narrows any of these. It reads
  `LINE_CHANNEL_ACCESS_TOKEN`, `PUBLIC_BASE_URL` and the LIFF ID from the environment or `.env`.
  Add every new card to its `samples()`.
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
(per-route query allowlists via `owner_with_query`; write routes require `verified_owner`
with no query string). Verified tokens are cached in `app.state.webapp_verify_cache`
(`OrderedDict` bounded to `VERIFY_CACHE_MAX_SIZE` = 1024 LRU entries) keyed by
`sha256(channel_id + ":" + token)` — never storing raw bearer tokens — with TTL capped at
`min(cached_at + 60s, exp)` and immediate eviction on clock jump or expiry; failed
verifications are never cached. `webapp_routes.py` serves the APIs, the SPA shell for
`/app/`, the tab paths in `SPA_TABS` and the standalone pages in `SPA_PAGES` (`start`), and hashed files from `webapp/dist/assets`. Pytest
uses a stand-in dist (see the `web` fixture), so backend tests never need a frontend build.

The Mini App applies the theme in `main.tsx` before render. Settings saves the
theme preference in browser storage (`mootun:theme`). System follows live device changes
and defaults to light if the device preference is unavailable. `index.css` defines semantic
surface, text, money, hero and category tokens, with overrides under `[data-theme="dark"]`.
`HeroCard`, `InsetTile`, `Amount`, `CategoryIcon`, `ShareBar`, `DeltaPill` and `EmptyState`
are shared visual components. Category icons reuse the paths from `icons/category-*.svg`.
Use `money.ts` for amounts and CSS tokens for chart colors.

One look everywhere:
- Every visible amount is an `Amount`: bold, satang at 0.6 of the baht and never below 12px. `expense` and
  `income` always carry − and +, `transfer` has no sign, `balance` is the month's result ("ติดลบ"), and `total`
  is a standing figure (account, goal, table cell) signed only below zero. `baht()` stays for sentences,
  tooltips and aria-labels. `fit` is the largest font size in a query container: the amount shrinks to stay
  inside. `fitAmount` reserves the width from the real glyph widths of the 700 weight, so change the font,
  the satang size and that maths together. Tests find an amount with `amountText()` (`src/test/amount_text.ts`).
- A category is its `CategoryIcon` plus its own colour: `TransactionRow` and `ShareBar` are shared by the tabs.
  Headings are plain ink; red and green stay on amounts and the รายจ่าย/รายรับ labels; transfers are neutral.
- A day's heading is `dayLabel(day, today)` ("วันนี้ · 13 ธ.ค.", "เมื่อวาน · 12 ธ.ค.", "11 ธ.ค.", with the year
  when it is not this one). On รายการ it is sticky inside its own `data-day` group; keep it first and in the
  flow there, because `?date=` scrolls to the group.
- In the monthly chart expense bars are solid and income bars outlined, and the legend draws the same marks.

Answer first (สรุป and วิเคราะห์):
- The month's result is "สุทธิ" in the app, the chat summary card and its altText, never "คงเหลือ". "ยอดคงเหลือ" is
  only for a real account balance. The welcome pictures and `WELCOME_CARDS` keep their old wording for now.
- สรุป: hero, greeting and tips, checklist while unfinished, shortcuts, recent rows, categories, accounts. The
  hero's line against the same days of last month is `HeroComparison`; if that read fails only the line goes.
  The tips card has one fixed link to วิเคราะห์: never parse the advice text.
- วิเคราะห์: `SpendingHero`, categories, calendar, cumulative chart, history. The order never changes;
  `?section=categories` scrolls to the categories (`useScrollTarget`). The hero is always the current month.
  `Analysis` reads the days (`useDaily`) and hands them down, so the hero and the calendar share one read
  while they show the same month. Months without records fold into one line of the history.
- The comparison's words live in `comparison.ts`, which must not import the charts: สรุป uses it, and Chart.js stays
  in the lazy Analysis chunk. A tap on the cumulative chart shows that day's `runningTotal` (whole satang) for both
  months; the table below it is the accessible version.

การออม and ตั้งค่า:
- การออม: the goal is the mint `HeroCard`, and the form right below it has the page's only `btnPrimary`. Editing the
  goal hides that form (`hidden`, never unmounted: it holds the amount, an in-flight save and its `request_id`).
  The saved notice takes the place of the form's note, and a goal notice sits below the hero, so nothing above the
  tapped button moves. `.savings-progress` is outlined in its fill colour: 3:1 or more on mint, tested.
- Empty pages use `EmptyState` (pig, one line, next step). Leave out `action` when the next step is the form below it.
- ตั้งค่า: one `SettingsGroup` (h2 plus one card) per group, in the order `phase_ui6_settings.test.tsx` fixes; Delete All
  is last, on its own card. A simple action is a `SettingsRow`; what it opens comes below it. Only the chat commands
  and the privacy text fold (`SettingsFold`, a native `details`). Never fold the AI text, the free-tier notice or
  the provider, and keep them before the switch. The Sheets and AI parts hold their place while they are read;
  `sheet_place.ts` keeps the last height of the Sheets part, in rem and nothing else, in `localStorage`
  (`mootun:sheet-height`; preview neither reads nor writes it). A new stored key needs the allowlist in
  `test_webapp.py` and the privacy text in ตั้งค่า.

Large text (checked at 130% and 200% of the root font): `body` uses `overflow-wrap: break-word`, so a Thai word
never splits to make room for a neighbour; text the user typed gets `wrap-anywhere` where it shares a row. Rows
use `flex-wrap` or a container query in rem (`@max-[13.2rem]:`), which follows the root font. Page margins, card
padding, icons and the tab bar use the capped tokens in `index.css` (`gutter`, `tap`, `icon`, `--tab-*`): use
those, not `px-5` or `size-11`, in new pages.

The raised `+` in `TabBar.tsx` sits between the second and third tabs on all five
`SPA_TABS` when the session is ready; the Transactions page no longer has its own FAB.
`App.tsx` mounts one `AddSheetProvider` (`frontend/src/add_sheet.tsx`): call
`useAddSheet().open({ type })` for a preselected `expense` or `income`, or `open()` for the
normal sheet. After a successful save, `useDataVersion()` lets the current page refresh its
reads (see "Steady data" below). The Summary checklist hides once complete and remembers completion with only a
`"1"` flag in `localStorage` (`mootun:checklist-done`); preview neither reads nor writes it.
Analysis links a calendar day to `/app/transactions?date=YYYY-MM-DD`: Transactions loads
that month and scrolls to the matching day group if present. Invalid or duplicate `date`
parameters are ignored.

Scroll position is owned by `ScrollKeeper` (`frontend/src/scroll.tsx`; browser restoration is
off): another tab or page opens at the top, tapping the open tab goes to the top (the tab links
pass `TO_TOP` as link state; never scroll in their click handler, or the entry being left loses
its position), a query-only change stays put, and Back/Forward restore that entry's own position
as its content arrives. A linked day or section goes through `useScrollTarget`, which lands once
per visit, follows late data above it until the reader touches the page, and yields to a Back
restore. New deep links must use it rather than calling `scrollIntoView` from an effect.

Hiding the app takes every page down (`session.tsx`) and shows nothing until it is back. What
comes back is kept in memory only, never in `localStorage`/`sessionStorage`:
- `useReturnToPlace` (`App.tsx`) puts the scroll position back, and `useKept(name, initial)` is
  `useState` for a choice on the page (month, filter, range, category type; never amounts or typed
  text). Both belong to the visit, so another tab starts afresh. A `?date=` or `?section=` link
  still in the address wins over the remembered position.
- The add sheet (`AddSheet.tsx`) stays mounted above the pages and draws nothing while hidden; the
  edit sheet keeps its values in the module variable `open`. A draft is forgotten on save, on an
  accepted discard, on closing while visible, and (add sheet) when the LINE sign-in is lost. An AI
  proposal is not read again. The categories are: back in the app, the sheet shows its placeholder
  until they arrive, then the draft.
- **One entry makes one row.** An add whose answer never arrived keeps its payload and `request_id`
  in `sent`; `store()` resends exactly that pair before anything else, then PATCHes the row if the
  values changed since. Never mint a new `request_id` while a pair is unsettled, and never let an
  attempt that was let go (`live()` false) clear it.

Steady data: every read goes through `useMe(path, version)` (`session.tsx`), which follows one rule.
- Reading the same path again keeps the last `data` and sets `refreshing`; `loading` is true only when
  there is nothing to show, never beside `data`. Another path, session or token returns no data from
  its very first render, so a number cannot appear under a month, filter or range it was not read for.
  A failed read leaves only the error, also in the สรุป hero (`summaryError`). Hiding the app or
  losing the sign-in drops everything, and late or overtaken answers are ignored. Pages keep no copy of a previous answer and need no check for one.
- After a write that moves money, call `useBumpDataVersion()` once. Never add a `retry()` of the same
  read or a `key` that remounts a card. A save reads each path on the open tab once, and no other tab's.
- While `refreshing`, numbers are not dimmed, blurred or covered: the region only says so with
  `aria-busy` (`busy` on `Card` and `HeroCard`). A form that sends a whole record (account, goal) is
  `inert` until the new values are in, or it would put the old ones back.
- Placeholders are as tall as what they stand for, in rem or inside the value's own line (`Skeleton`,
  `SkeletonText`, `SkeletonRows`): change a row's height and its placeholder together. A list of unknown
  length holds one fixed height. `MonthCalendar`, `CumulativeChart` and `MonthTotals` stay mounted and
  blank while another month loads. On สรุป the tips hold their place when they are likely to come
  (`tipsExpected`), and so does the checklist until this device has seen it complete.

`BottomSheetDialog` asks "ละทิ้งข้อมูลที่กรอกไว้หรือไม่" inside the sheet when `unsaved` is set (add
and edit sheets: the values differ from those the sheet opened with, prefill included) and the
backdrop, X or Escape is used; never `window.confirm`. The phone's Back button is not guarded. Busy
buttons say "กำลังบันทึก…" or "กำลังลบ…". Delete needs a second tap within 6 seconds, and not within
400 ms of the first.

The account and category sheets in ตั้งค่า follow the same rules: `sheet_draft.ts` keeps which sheet and
editor were open and what was typed, in memory, until it is saved, discarded, closed while visible or the
sign-in is lost. A button inside a sheet that gives up its form (กลับ, ยกเลิก, เก็บถาวร) goes through
`useSheetLeave()`, so it asks too. A new row goes through `addOnce` (`sheet_draft.ts`), which settles a try of unknown
outcome before it sends anything else. The steps to link a sheet stay open over a hide; the link typed there does not.

Forms and refusals: a field spreads `refusal(id, message)` and its `FieldHint` has the id `<id>-hint`;
`useShowRefusal(formRef, error)` then moves the focus to the refused field and scrolls the message into view,
so pass it a new object for each refusal. In ตั้งค่า the Sheets and AI parts show their heading and a retry when
their read fails (Sheets not where the device remembers height 0, i.e. no such feature). `Connecting` (`App.tsx`)
offers a retry after 8 seconds, which reloads the page.

Motion (values in `plan/active/ui_motion_brief.md` §5; no animation library, transform and opacity only):
- A sheet closes at once: React unmounts it, and the draft, focus and scroll lock follow exactly once. What
  slides away for 180 ms is the dropped element, put back as a picture by `playSheetExit` (`sheet_exit.ts`),
  called only from `BottomSheetDialog`. Nothing may wait for it. It is inert, lets taps through (except the
  rest of the double tap that closed the sheet), and goes at once when another sheet opens or the session's
  signal is aborted (app hidden, sign-in lost). Without a running animation there is no picture.
- `SAVED_HOLD_MS` (500) is the hold after a save; a delete with the undo note keeps 1600 ms. An edit that
  returns to the chat sets `withApp`, so the Mini App closes without an exit.
- `useGoalGrowth` (`goal_growth.ts`) moves the savings bar through a ref, only for the read after an amount
  saved on this page for the same goal (title, target, deadline). When that completes the goal, the
  celebrating pig arrives once after the bar; a reached goal opened later shows it still.
- `HeroAmount` fades the old number out over the new one when it changes within the same month. It needs a
  `relative` query container of its own and an opaque background from `look`.
- `.rise` on สรุป is the hero's alone, once per page load. Ask `motionAllowed()` before starting motion from
  JavaScript; the global reduced-motion rule in `index.css` covers CSS.

Each tab gets a visually hidden `h1` with its name and the title `<ชื่อ> · MooTun` (`App.tsx`);
the visible "หมูตุ๋น" is plain text. Radio groups use `radioArrows` (one tab stop, arrows move
and select). Press feedback is scale on the + button, shortcut tiles and buttons, colour only
(`active:bg-track`) on tabs, calendar days and list rows; name `scale`, not `transform`, in the
transition list, because Tailwind 4 writes `active:scale-*` to the `scale` property.

GET routes use `ReadOnlySession` (SELECT-only guard). Both Phase 3 routes use
`owner_with_query` and the verified LIFF owner, reuse the Phase 2 daily/streak/insights
helpers, and perform no writes:
- `GET /api/me/analytics/daily?month=YYYY-MM` allows only `month` (defaults to the current
  Bangkok month; an invalid month returns `422 INVALID_FIELD` with a Thai message).
  Returns `{currency, timezone, month, previous_month, today, days, previous_days,
  comparison, as_of}`. Both day arrays include every day, even when there are no records.
  Each entry is `{date, income_baht, expense_baht, income_satang, expense_satang}`;
  `_baht` values are two-decimal strings for display and `_satang` values are integers for
  charts and calendar shading only. `comparison` contains `as_of_day`,
  `current_expense_baht`, `previous_expense_baht`, absolute `difference_baht`, and
  `direction` (`more`, `less`, or `same`).
- `GET /api/me/insights` allows no query parameters. Returns `{greeting, advice,
  streak: {days, last_recorded_on}, checklist: {items, done_count, total, complete}, as_of}`.
  `advice` is a list of zero to two strings (empty if the current month has no records).
  `last_recorded_on` is an ISO date or `null`. The checklist has three `{key, done}` entries:
  `first_transaction`, `savings_goal`, and `three_day_streak` (done when `days >= 3`).

All `/api/me/*` write routes cap body
size at `MAX_BODY_BYTES` (4096), enforce exact JSON key sets (`422 INVALID_FIELD` with
specific Thai `message` per field), validate amounts as JSON strings via
`webapp_edit.normalize_amount_baht` / `frontend/src/amount.ts` (Thai digits `๐-๙` → `0-9`,
optional comma-grouped thousands, max 9 integer digits, `Decimal > 0`, `[0-9]` only), and
commit via `database.session_scope()` inside `run_in_threadpool`; other users' and missing
ids give the same 404. Write endpoints:
- `POST /api/me/transactions` (`201` created item; idempotent replay `200` same item, or
  `404` if since deleted), `PUT /api/me/transactions/{id:int}` (also `PATCH`), `DELETE /api/me/transactions/{id:int}` (`204`)
- `PUT /api/me/savings` (`200` goal payload), `POST /api/me/savings/progress` (`200` goal payload, `404` if no goal)
- `POST /api/me/feedback` (`204`, integer rating 1–5, optional comment ≤ 1000 chars)
- `POST /api/me/export` (`200 {url}`, `404` if no transactions, `503` if the base URL (`PUBLIC_BASE_URL`, else `RENDER_EXTERNAL_URL`) is missing/invalid)
- `POST /api/me/delete-all` (`200 {action_id, version, transaction_count, expires_at}` with
  2-min `WEB_CONFIRM_DELETE_ALL_TTL`, `404` if no user data), `POST /api/me/delete-all/confirm` (`204`),
  and `POST /api/me/delete-all/cancel` (`204`); stale/mismatched/expired actions return `409 CONFLICT`.

Delete-all is channel-bound: chat stores `confirm_delete_all`, the Mini App stores
`web_delete_all`. Chat `ยืนยัน` must never execute `web_delete_all`, and the web
confirm/cancel routes must never consume a chat-created action. Chat writes and Mini App
add/edit (PATCH)/delete/savings/feedback writes discard both types
(`repository.DELETE_ALL_ACTION_TYPES`); an invalid (422) or missing-row (404) edit keeps it.
Free-text fields (`description`, savings `title`, feedback `comment`) refuse NUL and lone
UTF-16 surrogates with a Thai `422 INVALID_FIELD` (`webapp_edit.reject_unsafe_text`):
PostgreSQL cannot store them, and SQLite tests would never show the production 500.

Retry-prone Mini App writes (`POST /api/me/transactions`, `POST /api/me/savings/progress`,
  `POST /api/me/feedback`, `POST /api/me/categories`, `POST /api/me/accounts`,
  `POST /api/me/onboarding/complete`) take a client-generated 32-character
lowercase hex `request_id` and claim
`web:<sha256(owner|route|request_id)>` via `repository.mark_webhook_processed` in the same
DB transaction (`reply_sent=True`; `response_text` holds only the created row id when needed
for `200` replay).
Savings progress cannot be edited, so a changed amount after a lost answer is a new `request_id` with the
optional `replaces` (up to 20 earlier ids of the same entry, newest first): in one transaction the server takes
back what those tries added and claims the ones that never came, so a late one counts for nothing. Its claim
therefore holds `<goal id>:<satang>`, and only a try for the same goal is taken back.
Editing, adding, or deleting rows drops conflicting pending confirmations via OCC (`409 CONFLICT` on race).
`DELETE /api/me/transactions/{id:int}` calls `repository.delete_transaction_with_undo`
(creating the `undo_delete` snapshot and preserving any active draft). The pencil (✎) on
chat cards opens `/transactions?edit=<id>`, which `Transactions.tsx` turns into
`components/EditSheet.tsx`. When opened from a chat card (`fromChat=true`), saving posts
`แก้รายการ #<id> แล้ว` and deleting posts `ลบรายการ #<id> แล้ว` as the user via
`liff.sendMessages` (needs the LIFF `chat_message.write` scope in the LINE console);
`app.EDIT_RECEIPT` and `app.DELETE_RECEIPT` answer before any pending-state read with a
fresh "แก้ไขสำเร็จ" card or "ลบสำเร็จ" card (with `[↩️ เอาคืน]` postback button).
LINE cannot change a sent card, so edit paths (`EditLatestCommand`,
`PartialEditLatestCommand`, and Mini App `PATCH`) save what they replaced in
`transactions.edited_from`/`edited_at`, and for `repository.EDIT_DIFF_WINDOW` (10 min) the
"แก้ไขสำเร็จ" card strikes the changed old values through (`flex._replaced_line`).

Chat commands also support deterministic partial edits of the latest transaction
(`PartialEditLatestCommand` via `repository.update_latest_transaction_fields`, e.g. `แก้ 60`
or `แก้ เมื่อวาน` or `แก้ 60 เมื่อวาน`, keeping unchanged fields intact while full
`แก้ ข้าว 60` continues to use `EditLatestCommand`) and atomic multi-line batch entry
(`parser.parse_batch` → `BatchCommand` / `BatchError`, optional first-line date header + up
to 20 unambiguous single-item lines; if any line is ambiguous or invalid, zero rows are
written and the exact offending line number is reported).

In `app.py::line_webhook`, raw-body HMAC verification and JSON validation run first on the
async loop; synchronous DB helpers (`_webhook_event_seen`, `_process_webhook_event`,
`_finalize_webhook_replied`) run via `fastapi.concurrency.run_in_threadpool` so database I/O
never blocks the event loop. Outbound `_send_reply` errors are isolated per event in a
multi-event batch: `LineRequestError` with `status_code == 400` (expired/invalid one-time
`replyToken`) logs warning without secrets, finalizes the event as `reply_sent=True`, and
lets remaining events finish with `200 OK`; any other `LineAPIError` leaves `reply_sent=False`
with cached reply intact, finishes processing the remaining events in the batch, and returns
`502` afterward so LINE redelivers only unsent events.

Chat cards copy the ref bot's layout (`plan/active/ref_gap_audit.md`, memory
`match-the-ref-exactly`): `handle_text_message`/`handle_postback` return a `Reply`
(`replies.py`: text = altText, the Flex card and optional quick replies). `flex.py` builds cards
(pure JSON; visible amounts via `messages.format_amount`: whole baht bare, otherwise two satang
digits, like the Mini App's `฿1,250.50`). The date line comes from
`messages.format_card_datetime(occurred_on, occurred_time)` ("1 พ.ย. 2569 22:42"; the time only
when explicitly recorded, never inferred from `created_at`).

Short event cards use one template, `flex.notice_card(kind, title, lines, ...)`: kind `success`,
`info`, `ask`, `warn` or `oops` (title icon in `flex.NOTICE_ICONS`), the record card's header with
the pig, one or two body lines, at most two `flex.notice_button`s (pink primary, grey secondary,
red danger), an optional small footnote and text link, never emoji. Build the `Reply` with
`replies.notice_reply(..., base_url=, pose=)` so altText and pictures match everywhere; fixed
wording lives in `messages.Notice` constants. `Reply.then` is a second message sent after the
first (it takes the quick replies).

Every reply is a card; no text message type is left (only a row cached before phase 4 still replays as
the text it was stored as). `messages.Card(kind, title, lines, pose, footnote)` holds a card's short words
(about 24 characters of title, one or two lines, no emoji) and `replies.card_reply(card, base_url=, alt=,
buttons=, quick_reply=)` builds the reply; app.py wraps it as `_card(...)`. The altText stays the plain
wording of the matching `messages.format_*` (so notifications, replay and tests read as before) and holds
at most one emoji, which is why the batch, recent, savings and help-topic wording carry no row icons
(`HELP_TOPIC_ALT` drops the topic body's pig). `format_*` functions are altText only; the static tests in
`test_phase4_cards.py` fail on any bare-string `return` in the reply code, any `Reply(` without `flex=`,
and any unused `format_*`. Groups: unreadable messages (`_unknown_reply`: oops/ask, pose confused,
[ลองพิมพ์ ข้าว 50] types into the keyboard without sending, [ช่วยเหลือ]); follow-up asks (pose ask, the
direction and account chips kept, [ยกเลิก] sends "ยกเลิก"); confirmations and timeouts (warn/info,
[ยืนยัน]/[ยกเลิก] are message actions sending those exact words and the quick replies stay, Delete All
names the transaction count and that it cannot be restored); savings (`flex.savings_card` with a progress
bar, pose savings, celebrate once the goal is reached); latest transactions and a saved batch
(`dashboard.recent_card`/`batch_card`, at most 10 rows, category icons, amounts colored by type, no pig;
"ล่าสุด" now shows 10 rows); export (a [ดาวน์โหลด] uri button only: the link is in neither the card nor
the altText, and `line_fakes.visible_text` appends it for tests); feedback and problem reports (pose
help); help (pose help, five chips) and its topics (at most three lines via `max_lines=3`, privacy uses
pose privacy); concurrency retry (`_retry_reply`, `PENDING_ACTION_RETRY_REPLY` is its altText); a batch
error card names the offending line in its title. `card_preview.py` lists every one as `p4-*`.

`postback.py` accepts only `a=del&t=<id>`,
`a=undo&id=<hex32>`, `a=help&t=<topic>` (5 topics), `a=compose` (rich menu "จด" tile →
`flex.compose_card`), `a=aic&v=1` / `a=aic&v=0` (AI consent), `a=ais&id=<hex32>` (save an AI
proposal), and `a=aix&id=<hex32>` (cancel it); anything else, including `richmenu=…` (keyboard tiles and the card's
[จดเลย] button), is claimed with no reply. Card ✕ calls
`repository.delete_transaction_with_undo` (supersedes any pending action, keeps the
draft). Card replies are cached as JSON in `processed_webhook_events.response_messages`
for redelivery; plain text still replays from `response_text`. Both fields are cleared by
`mark_webhook_replied` once a LINE send succeeds (the row stays for dedupe).
`repository.purge_expired_records` deletes `reply_sent=True` rows older than 14 days
(`PROCESSED_WEBHOOK_TTL_DAYS`; unsent webhook events are never deleted), deletes expired
export tokens, and clears leftover cached replies on sent chat events while preserving
`response_text` on `web:` idempotency rows until they age out after the 14-day TTL;
`app.run_retention_purge` calls it at startup and as a webhook background task, at most
hourly per process (conftest keeps it off unless a test opts in). At send time
`_with_help_chips` adds the Help quick replies to any reply without its own chips (except
the "จดเลย" card); quick-reply labels must fit LINE's 20 UTF-16 units. A
reply that started the loading indicator waits until `LOADING_MIN_SECONDS` have passed
(conftest sets it to 0). Artwork: owner PNGs in
`media/` named `pig-<record|edit|delete|restore>.<8 hex>.png`, plus icons
`icon-<name>.<8 hex>.png` (card titles and buttons, Help chips; names in `media.ICONS`), served at `/media/`,
URLs built from `webapp_auth.export_base_url()` (`PUBLIC_BASE_URL`, else `RENDER_EXTERNAL_URL`); cards and chips omit the image when missing
(card buttons then fall back to the text glyphs ✎ ✕).
Icons are hand-written SVG in `icons/`, never emoji (owner's rule); LINE takes only PNG/JPEG, so
`python icons/render.py` (needs Playwright's Chromium) rewrites `media/icon-*.png`, and
`richmenu/build_images.py` renders the menu tiles from the same SVGs. Tests use
`line_fakes.LineRecorder` to capture `reply_text`/`reply_messages`/`start_loading`.

Welcome (a `follow` event and the command `เริ่มใช้งาน`, handled before any pending-state read) is
`replies.welcome_reply`: a `notice_card` greeting (`info`, pose `wave`) and a second message, the
5-bubble carousel `flex.welcome_carousel` (words in `messages.WELCOME_*`, altText
`WELCOME_ALT`). Each bubble is a hero picture, a bold heading, a line, and the same pink button
"เริ่มใช้งาน (1 นาที)" opening `https://liff.line.me/<LIFF_ID>/start`; without a LIFF ID the button
is a `richmenu=compose` postback that opens the keyboard with "ข้าว 50" typed in. Bubble 5 adds
the small print about data per LINE account. No AI card follows. `เริ่มใช้งาน` with anything after
it answers `replies.onboarding_usage_reply` (an `ask` card whose button sends the exact command).
A first-seen `follow` starts the loading indicator like messages do; a failure never blocks the reply.
Pictures: `media/welcome-<1-5>.<8 hex>.jpg` (JPEG, one 20:13 size of 1000×650, at most 300 KB, served as
`image/jpeg`; LINE shows a Flex image only up to 1024×1024 px, and `test_media_limits.py` enforces that for every file in `media/`), made by `python welcome_images.py` (dev-only; Playwright Chromium renders an HTML
phone mock plus the card's pig pose, because Pillow cannot shape stacked Thai vowels; `--only N`,
`--sheet FILE`). A missing picture drops only that hero (a pink band stands in); the heading and
line are never inside the picture.

Rich menu (separate from the web deploy): `richmenu_config.py` is pure data (areas,
actions, aliases `mootoon-page1/2`); `richmenu_deploy.py` publishes it with the
committed `richmenu/page*.jpg`. Message buttons must stay valid parser commands
(`test_richmenu.py` enforces it). Page 2 labels are drawn by Pillow without raqm, so
avoid stacked Thai marks such as "ตั้ง". Page 1's "จด" tile sends `a=compose` and its
"สรุป" tile (`R1A`) sends `สรุปเดือนนี้`. The tab links and Help tile remain available.
The webhook ignores the menu's other (`richmenu=…`) postbacks.
Config changes reach users only after the "Deploy rich menu" workflow runs with `dry_run`
unticked (it defaults to a dry run, which changes nothing at LINE). The menu's LIFF ID and
`MINIAPP_DEVELOPING_LIFF_ID` on Vercel must name the same internal channel (Developing
`2011960945-…` or Published `2011960948-…`): otherwise `liff.init` fails inside LINE and the
Mini App shows only "เชื่อมต่อ LINE ไม่สำเร็จ" with a retry button.

`สรุป` and `สรุปเดือนนี้` return a Flex carousel (`dashboard.py`) with the original
`format_monthly_summary` text as altText. The cards show the month's balance, a same-date
expense comparison, the top five income/expense categories by amount, recording streak and
advice, a conditional savings goal, and a spending calendar. Cards link to the matching
Mini App tab when the LIFF ID is configured and provide chat commands otherwise.
All 26 `category-*.svg` files also render to chat PNGs in `media/` via `icons/render.py`.
Receipts, AI proposals and the LINE dashboard use the owner's category styles for the
transaction type. Unknown names fall back to `category-other`/grey. The dashboard uses
light-theme colors and omits images for unavailable PNGs.
`repository.daily_totals` groups by `occurred_on` and fills every day in both months with
integer satang values. `month_to_date_comparison` uses matching day numbers and caps the
prior period at month end. `recording_streak` counts distinct Bangkok `created_at` dates
back from today or yesterday. `insights.py` provides the Bangkok-time greeting, savings pace,
and up to two deterministic tips. Spending estimates start on day seven with at least
three days of spending, and compare only elapsed dates.

Single-bot setup with TripFund (group trip bills, a separate Next.js repo that lives in
`./TripFund/`: gitignored here, its own git (private GitHub repo HDEVSDOTCOM/TripFund), its own `AGENTS.md`/`STATUS.md`;
run its commands from that folder): one LINE channel, whose
webhook URL points at TripFund. TripFund forwards 1:1 events that are not its own to
`/webhook` here, re-signed with the shared channel secret, so nothing in the webhook
changes. The OA kept is MooTun's (TripFund never had its own); TripFund runs on Railway with
a `/data` volume (SQLite + slips), and the go-live checklist and rollback are in TripFund's
`README.md` ("รวมบอทกับ MooTun"). `TRIPFUND_LIFF_ID` (unset = off) adds `tripfund_liff_id` to `/app/config.json`
(header link in the Mini App) and a button on rich menu page 1, whose art is then
`richmenu/page1-tripfund.jpg` (rebuild: `python richmenu/build_images.py --tripfund`).
The deploy workflow reads it from the repository variable of the same name.

Phase 1B stores at most one incomplete transaction per user in
`pending_transactions`. `parser.parse_followup()` safety-checks each new message and
merges structured evidence only; never concatenate draft text with follow-up text.

- Tests and docs live at repo root (`test_*.py`, `PRODUCT_SPEC.md`, `PILOT_TEST.md`).

### Start page (`/app/start`)

First-time setup in the Mini App: `frontend/src/routes/Start.tsx` (steps, answers, saving) and
`components/StartSteps.tsx` (controls). It is a page, not a tab: `SPA_TABS`/`TABS` stay at five, and
`App.tsx` renders it without the header, tab bar or +. Steps: default categories to show, the main
account's opening balance (`PATCH /api/me/accounts/main`), the savings goal (`PUT /api/me/savings`,
keeping an existing deadline), AI consent (only when `ai_available`), and where the user heard
about MooTun. Every step can be skipped. [ถัดไป] writes only a changed answer; skipping drops the
unsaved one. Typed answers stay in memory while the app is hidden, and `localStorage`
`mootun:start-step` holds only the step's name so a closed page continues there. Reopening after
finishing starts at step 1 with the saved values. Preview walks the steps without writing.

The last button completes onboarding, sends `ตั้งค่าหมูตุ๋นเสร็จแล้ว` as the user and closes the
Mini App; when LINE cannot send (outside a chat, or no `chat_message.write` scope) it opens the
summary instead, without an error. `app.START_RECEIPT` answers that exact text before any
pending-state read with `replies.start_ready_reply`, whose button opens the keyboard with
"ข้าว 50" typed in (`flex.notice_button(fill_in=)`, postback `richmenu=compose`).

- `GET /api/me/onboarding` (no query) returns `{completed, source, ai_available}`.
- `POST /api/me/onboarding/complete` takes exactly `{request_id, source}`; `source` is one of
  `webapp_edit.ONBOARDING_SOURCES` or null. Returns `200` with the same shape as the GET, also on
  replay (`404` if Delete All removed it since). A repeat changes `source`, never `completed_at`.
- `PUT /api/me/category-visibility` takes exactly `{expense_hidden, income_hidden}`, replaces the
  whole hidden set and returns it in default order. Only default categories of that type are
  accepted: custom ones, `อื่นๆ` and `รายรับอื่นๆ` give `422 INVALID_FIELD`.

`onboarding_profiles` (one row per finished user) and `hidden_default_categories` (one row per hidden
name) are removed by Delete All, and both writes share the owner write lock and discard a pending
delete-all. Hiding affects only the Mini App's add/edit pickers (`visibleCategories`): `GET
/api/me/categories` keeps the full name lists and marks items `hidden`; the rules, the AI, saved
rows and what the API accepts are unchanged, and a row's own hidden category stays selectable.

### Phase 4B: AI-assisted reading

`ai_parser.py` is an outer layer, not part of the rules parser. Only an
`UnresolvedCommand` with a likely money amount can reach it. The webhook requires the
feature flag, a key, explicit consent, and available quota. The consent card appears only there,
as the answer to such a message from a user with no decision (every time until they answer),
never on follow or with another reply. It sends nothing to Anthropic; after opting in, the user
must resend the message. Every AI event (turned on, declined, cancelled, expired, limit reached,
proposal) is a card with the `ai` pig; the daily-limit notice follows the unresolved text as
its own card. The Anthropic request
contains only that message, today's Bangkok date, and the supported category and account names as
user input/context, never the LINE user ID or chat history. Invalid results, timeouts,
and API errors fall back to the ordinary unresolved reply. AI logs contain operational
metadata only, never message or response contents.

The webhook claims the event and reserves quota atomically before calling Anthropic
outside the DB transaction, using the existing loading indicator. Redelivery never
calls the AI again: it reuses a cached unsent reply when available; an in-flight duplicate
without a cache does not send a reply. A validated result becomes `confirm_ai_tx` in the
single `pending_actions` slot, with `target_transaction_id=0`, `snapshot_*` fields, and a
10-minute TTL. It uses action identity and version OCC like `confirm_delete` and does not
replace an active non-AI action. It does not use `pending_transactions`: that is the
one-per-user incomplete chat draft, and `parse_followup` must never mix it with an AI
proposal. Chat text `ยืนยัน` cannot confirm it. The Save postback consumes the proposal
once; Cancel discards it. When LIFF is configured, Edit opens `/transactions?ai=<hex32>`
with only the opaque ID. An owner-verified `GET /api/me/ai-proposals/{action_id}` supplies
the live values to AddSheet; opening the sheet writes nothing, and saving the edited
values is a separate, explicit Mini App submission.

- `ai_consent`: one row per user for the latest opt-in/out and its timestamps. Settings
  uses owner-verified `GET` and `PUT /api/me/ai-consent`; the write body is exactly
  `{consented: boolean}`.
- `ai_usage`: one row per user with the Bangkok day, count, and last limit-notice date.
  The count resets when the next reservation falls on another day. Limits produce the
  usual unresolved reply plus a short notice at most once per user per day.
- `ai_usage_monthly`: system-wide count per Bangkok month; no user IDs or message
  contents. Failed calls still count. Delete All removes that user's consent, daily
  counter and pending proposal, but leaves the non-user-specific monthly counts intact.

Vercel config: `AI_PARSER_ENABLED` defaults to `off`; `ANTHROPIC_API_KEY` is provided
only through the host's secret environment. `AI_BASE_URL` points at another server: a URL ending
`/chat/completions` uses the OpenAI shape (MaxPlus pool:
`https://api.maxplus-ai.cc/aws-quick/v1/chat/completions`), anything else is an Anthropic
Messages base; non-https turns AI off, never falls back. `python ai_parser.py` sends one
made-up message to check key, model and speed. `AI_MODEL` sets its model id (default `claude-haiku-4-5`; `temperature`
is sent only for that default). The consent card says only "external AI service", in two lines,
and links ("อ่านรายละเอียด", when LIFF is configured) to `/app/settings?section=ai`, which scrolls to
the full text and the configured host. For a Gemini host the card adds
`messages.AI_FREE_TIER_FOOTNOTE` and both Mini App prompts `messages.AI_FREE_TIER_NOTICE` (free
tier: may be trained on and read by people, 18+) unless `AI_PAID_TIER=on`. The Mini App shows
asks only in step 4 of the start page and in Settings, never on the tabs. The `ai_consent_prompt` table is no longer written (Delete All
still clears old rows). Nothing reaches the provider before a yes.
With `AI_BASE_URL` set the key is `AI_API_KEY`, never `ANTHROPIC_API_KEY`. A stored yes
counts only for the host it was given to (`ai_consent.provider`, NULL = Anthropic); a no stays a no. Missing key or flag off leaves the existing
chat reply unchanged, without AI-specific DB reads in the chat parser path.
`AI_DAILY_LIMIT_PER_USER` defaults to `20`; `AI_MONTHLY_LIMIT_GLOBAL` defaults to `3000`;
`AI_TIMEOUT_SECONDS` defaults to `7` and is capped at `7` (TripFund's forwarder to `/webhook`
gives up after 8 s; raise both together). To turn the feature off for
all users, set `AI_PARSER_ENABLED=off` on Vercel and redeploy for the change to take effect.

### Phase 5: Custom categories

`user_categories` stores `id`, `line_user_id`, `transaction_type`, `name`, `icon`,
`hue`, `keywords` (JSON list), `sort`, and `created_at`. Each owner can create at most
30 categories total across income and expense. Category type is immutable. A name is
NFC-normalized and trimmed, with a 40-character limit. Normalized names cannot match
any of the 14 defaults or another custom category of the same owner and type; the DB
also enforces `UNIQUE(line_user_id, transaction_type, name)`. Defaults are read-only.
`category_style.py` defines the allowed icon and hue keys. A category can have up to
20 distinct keywords normalized by `taxonomy.normalize_keyword`, each non-empty and
at most 40 characters. Keywords cannot be command/direction words or pure numbers,
or duplicate a keyword in another custom category of the same owner and type.

`repository.py` owns validation and write locking; PostgreSQL serializes category
writes and writes of category references per owner. Rename updates that owner's
matching category references for the same type in one transaction: `transactions`
(including soft-deleted rows), `user_keywords`, `pending_transactions`, and
`pending_actions.snapshot_category` (matched by `snapshot_transaction_type`).
Confirmed deletion atomically moves transactions, drafts and snapshots to
`fallback_category(type)` (`อื่นๆ` / `รายรับอื่นๆ`), then removes the matching
`user_keywords` and the category. The reference updates do not touch money, IDs,
pending versions or expiry. Delete All removes the owner's custom categories too.
CSV uses the current category name in its original column.

The rules parser resolves category keywords in this order: remembered `user_keywords`
→ custom category keywords → taxonomy. The chat loads a single owner-scoped snapshot.
When the direction is known, the parser uses keywords for that type. Custom words
shared across types do not pick a direction on their own. Typo matching
uses the merged lexicon; the learned-words list and clear operation still target only
`user_keywords`. Transaction edits accept default and owner-defined categories for the
selected type, preserving the existing exception for an unchanged legacy category.
The AI receives the default and owner's category names by type (not keywords or styles),
validates against the same list, and rechecks the category before saving a proposal.

Category routes verify the LIFF owner and accept no query parameters:

- `GET /api/me/categories` uses `ReadOnlySession`. Returns `{expense, income, items}`;
  the name lists keep defaults first, followed by the owner's categories in sort
  order. Each item is `{id, name, transaction_type, icon, hue, keywords, is_default, hidden}`;
  defaults have `id: null`, `keywords: []`, and `is_default: true`; only defaults can be `hidden`.
- `POST /api/me/categories` takes exactly `{request_id, transaction_type, name, icon,
  hue, keywords}`. Returns `201` with the item; the normal `web:` idempotency claim is
  in the same transaction. Replay returns `200` with the current item, or `404` if
  it has since been deleted.
- `PATCH /api/me/categories/{id}` takes exactly `{name, icon, hue, keywords}` and
  returns `200` with the updated item.
- `DELETE /api/me/categories/{id}` requires exactly `{confirm: true}` and returns
  `200 {moved, moved_to}`. `moved` counts transaction rows, including soft-deleted rows.

All category writes use the standard `/api/me/*` body cap and exact-key rules, Thai
`422 {code: 'INVALID_FIELD', field, message}` validation, and `database.session_scope()`
in `run_in_threadpool`. For DELETE, missing or invalid confirmation is a `confirm`
field error. Default, missing and foreign category IDs return the same `404 NOT_FOUND`.

### Phase 6 accounts

`accounts` is owner-scoped. The first account or transaction write creates the cash
account บัญชีหลัก. A read can show that account before it has a row. A null
`transactions.account_id` represents main, including legacy rows. A transfer is one
row with a distinct `to_account_id` and affects both account balances atomically.
Debt opening balances are zero or negative and spending reduces them. The savings
goal stays independent. Monthly, category, daily and streak calculations exclude
transfers. CSV appends บัญชี and บัญชีปลายทาง and uses current account names.

`GET /api/me/accounts` uses the owner-verified read-only session and returns
`{items}` with decimal-string `balance_baht` and `opening_balance_baht`. The main
account uses a null ID before it is persisted. POST takes `request_id`, `name`,
`kind`, `icon`, `hue`, and `opening_balance_baht`. PATCH takes the same editable
fields and optional `archived` at `/api/me/accounts/{id}`. The alias `main` can
edit the main account's opening balance, icon and color before it has an ID.
DELETE takes `{confirm: true}` and returns `{archived}`. A transaction or live undo
snapshot referring to either side of the account requires archiving. Archived
accounts stay visible in Settings and can be reopened. Delete All removes accounts
under its existing channel-bound confirmation. Account writes and edits share the
owner write lock with category writes.

Transaction POST, PUT and PATCH accept account IDs for the verified owner. The
destination field is required for a new transfer. Explicit null selects main.
An omitted source on edit keeps the current source. An archived side can be
retained on edit. Undo snapshots and edit history carry both account IDs. SQLite
rebuilds the transaction table to update its CHECK constraints and retains
transaction IDs and the allocation sequence. PostgreSQL adds the nullable columns
in place under the startup migration lock.

The chat handles exact stateless commands first, including ยอดบัญชี. The rules
parser resolves explicit account and transfer syntax using the owner's active
account names, ignoring spaces and case. For income and expenses it then applies
the existing direction and category rules to the item text. An unknown account
returns owner-only quick replies that resend the corrected command. It bypasses
draft merging and AI. The consented AI fallback receives active account names as
context, with no balances, account IDs or stored transactions.

### Phase 7: Google Sheets

Decisions and sourced facts: `plan/active/phase7_sheets_design.md`. The feature exists only when
`GOOGLE_SERVICE_ACCOUNT_JSON` holds a usable service account key; otherwise the card and the
chat command are hidden, `GET` answers `{enabled: false}` and the other routes `404`. `sheets_api.py` talks to Google (RS256 token with `cryptography`,
REST over `httpx`, no SDK; knows nothing of the DB), `sheet_store.py` owns the two tables (knows nothing
of Google), `sheet_sync.py` joins them, `webapp_sheets.py` has the routes. Tests run the real client
against `sheets_fakes.FakeGoogle`; no test reaches Google.

**Every function that changes `transactions` must call `repository._record_sheet_event`** in the same
DB transaction. It adds nothing when the user has no linked sheet. Renaming or deleting a category or
account adds no rows: the `MooTun` tab is a log with the names of that moment; the export uses current names.

- `sheet_links`: one row per LINE user (several users may share a spreadsheet); `pending` → `active` ⇄
  `error`, or `closed` (after Delete All, no LINE ID). Linking proves edit access: the user types a
  6-letter code into A1 of the tab `MooTun-verify` (15 minutes; the sixth wrong try drops the code).
  Changing sheets means unlinking first. An existing `MooTun` tab with another header is never written to.
- `sheet_outbox`: one row per change, unique `event_key` (column A of the ledger), payload without the
  LINE ID and emptied once sent. `sheet_sync.send_for` runs as a background task after the webhook or
  Mini App answer (1.5 s budget, 1.3 s of it for Google); `/internal/purge` sends the rest once a day.
  A claim leases rows for 5 minutes and marks them `sending`; rows that may already be in the sheet are
  looked up by key before another append. Backoff 1 min to 6 h; the cron ignores it. Unsent rows are kept
  30 days, sent ones 14. Nothing here may fail or slow a recording.
- A lost sheet or permission sets `error`: sending stops, events keep queueing, and the user is told once
  in chat (an extra last card, `_with_sheet_notice`) and once in the Mini App (`sheet_stopped` in
  `GET /api/me/summary` until `POST /api/me/sheet/notice-seen`). Quota and server errors never do this.
- Delete All removes the link and queue, sends one last `deleted_all` row, and leaves the sheet's rows;
  the confirmation says so.
- Values are sent `RAW`; amounts become numbers only in `sheet_sync._baht`. Never log a sheet ID or URL,
  a row, the key or a token (logs name the link's number only; httpx's request log is filtered).

Routes (usual `/api/me/*` rules): `GET`/`PATCH {nickname}`/`DELETE {confirm: true}` on `/api/me/sheet`;
`POST /api/me/sheet/link {request_id, sheet_url}`, `/verify {request_id}`, `/resume {}`,
`/notice-seen {}` (`204`) and `/export {request_id}` → `{tab, rows}`: a new tab
`MooTun export YYYY-MM-DD` with the CSV's columns and rows (`export_rows.py` serves both).
Chat `เชื่อมชีต` answers with a card whose button opens `/app/settings?section=sheets`.

## Chat copy

Owner's choice (2026-12-14): every chat reply and card is formal, natural Thai with no
ครับ/ค่ะ and no chatty endings ("ได้เลย", "โอเค"); ask with "กรุณา", say "ไม่สามารถ" and
"เรียบร้อยแล้ว", and call the app "ระบบ". The one exception is the card title
"เปิดระบบ AI ของหมูตุ๋น พร้อมให้บริการแล้วครับ". `test_copy.py::test_chat_copy_is_formal`
enforces it for the chat modules, the web routes and the Mini App source. Command words the
user types are unchanged. The rich menu art keeps its own wording ("จด") by the owner's
choice.

Standing instruction (same date): when a later request, goal prompt or plan file supplies
user-facing Thai in a casual voice, rewrite it formally without waiting to be told again, and
say in the report which wording changed. This covers new and edited text in any part of the
product, including the Mini App; leave the rich menu art alone unless the owner asks.

## Critical invariants

- Money is stored as integer satang (`amount_satang`); parse with `Decimal`, never float.
- Webhook: HMAC signature is verified against the raw request body before any DB write;
  every event is deduplicated via `processed_webhook_events`.
- The parser must never guess without sufficient evidence. Direction may be inferred
  from explicit commands or deterministic semantic rules when unambiguous. If amount,
  direction, or other required information cannot be resolved safely, return an
  `UnresolvedCommand` rather than inventing a value.
- The rules always run first; the AI only proposes; the user confirms before saving.
  Opting in authorizes the external request, not a transaction write.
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
- Deploy on Vercel (`vercel.json`: build command, region `sin1`, `excludeFiles`, daily cron to
  `GET /internal/purge` with `Authorization: Bearer $CRON_SECRET`; 404 when `CRON_SECRET` is unset).
  Optional `PURGE_PING_URL` (an https healthchecks.io-style dead-man switch): the route GETs it after a
  successful purge and `<url>/fail` after a failed one, best effort, never logging the URL; unset = off.
  When `VERCEL` is set the app skips the startup and per-webhook purges and uses a small DB pool.
  `render.yaml` stays as the fallback host until Render is shut down. Env vars live on the host, not in the repo.
