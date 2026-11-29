# Phase 1J — Problem Reporting

**Status:** `DRAFT FOR ARCHITECTURE REVIEW`
**Baseline:** `main` at `c484f986defa48f9f57c364bbb42265cb2d1da13`

## 1. Problem / Product Outcome

Users currently have two ways to communicate problems: an external pilot channel, or a description embedded in rated feedback such as `เสนอแนะ 5 <ข้อความ>`.

Phase 1J provides a dedicated path for reporting an observed problem:

- No satisfaction rating is required.
- A nonempty problem description is required.
- Submission guidance encourages useful reproduction information without imposing a form.
- Reports are distinguishable from satisfaction feedback during developer inspection.
- Each saved report receives a stable, non-identifying reference.

The incremental capability is **identifiable, separately inspectable problem intake**, not another name for rated feedback.

The phase promises that a report is saved. It does not promise that it has been reviewed, that a fix is scheduled, or that the user will receive a reply.

## 2. Current Baseline

The current repository establishes:

- Phase 1H feedback is append-only user-owned data, included in Delete All and excluded from CSV.
- Valid feedback invalidates an observed active Delete All confirmation using OCC.
- Phase 1I onboarding is informational and returns before pending-state reads.
- Webhook processing already supplies signature verification, event claiming, transaction boundaries, response caching, and reply retry behavior.
- `database.init_db()` calls `Base.metadata.create_all`, supporting a new-table-only addition.
- Pilot documentation describes useful debugging information, but does not define mandatory in-bot fields.

Relevant integration points:

- `app.py::handle_text_message`
- `parser.py::parse_command`, `parse_followup`
- `repository.py::add_user_feedback`, `get_pending_action`
- `repository.py::get_user_data_summary`, `execute_delete_all`
- `models.py::UserFeedback`, `ProcessedWebhookEvent`
- `database.py::init_db`

## 3. Options Considered

| Option | Assessment |
|---|---|
| Add an alias for `เสนอแนะ` | Rejected. Still requires a rating and does not distinguish actionable reports from general feedback. |
| Extend `UserFeedback` with a discriminator and optional rating | Possible, but changes the existing required-rating model, database constraint, and semantics. Adds migration complexity to a shipped feature. |
| Separate rating-free report intent and table | **Chosen.** Accurately represents the data, preserves feedback semantics, permits separate inspection, and requires only a new table. |
| Conversational report wizard | Rejected for this phase. Introduces another incomplete-input lifecycle and interactions with financial drafts without sufficient evidence of need. |

## 4. Recommended Scope

Deliver:

1. One command: `แจ้งปัญหา <ข้อความ>`.
2. One required free-text body, maximum 1,000 characters.
3. One persisted report per successfully processed submission event.
4. One opaque reference in the success reply.
5. User-scoped developer inspection through the repository/database layer.
6. Delete All integration.
7. A help entry and concise submission guidance.

No report draft, category selector, mandatory severity, required version, or structured reproduction questionnaire.

## 5. User-facing Command Contract

### Valid forms

```text
แจ้งปัญหา พิมพ์สรุปเดือนนี้แล้วบอตไม่ตอบ
แจ้งปัญหา พิมพ์ข้าว 50 แล้วหมวดที่แสดงไม่ตรงกับที่คาด
```

Tabs, line breaks, and multiple spaces may separate the keyword from the body.

### Exact parsing rules

Apply `text.strip()` to the incoming command.

- Exact `แจ้งปัญหา`: return instructions; create no report.
- Keyword followed by whitespace: strip surrounding whitespace from the remainder and validate it as the report body.
- Empty remainder: return instructions.
- Body length 1–1,000: valid.
- Body length above 1,000: reject; do not truncate.
- Preserve internal whitespace, newlines, punctuation, Thai characters, and emojis.
- Measure length with Python `len()` after surrounding whitespace is removed. This is Unicode code-point length, not visual-character or byte length.
- Do not normalize money, dates, Thai digits, or letter case within the body.

### Missing-separator behavior

Reserve the complete leading prefix `แจ้งปัญหา`:

```text
แจ้งปัญหาใหม่
แจ้งปัญหา50
แจ้งปัญหา:บอตไม่ตอบ
```

These return the usage message because the required whitespace separator is missing. They never fall through into financial parsing.

This deliberately follows Phase 1H's conservative treatment of a recognized leading intent. It is stricter than Phase 1I's near-miss fallback behavior.

An occurrence of `แจ้งปัญหา` in the middle of an unrelated message is not a command trigger. No aliases are introduced.

### Content validation boundary

Do not assess whether a report is "good enough" through heuristics or AI. For example, `แจ้งปัญหา 50` is a valid text report, not a financial transaction.

Guidance encourages useful descriptions; validation enforces only the explicit format and length rules.

### No conversational continuation

A bare command does not open a report draft. The next message is processed normally unless it repeats the report command.

## 6. Parsing / Routing

Add typed parser results consistent with the existing frozen-dataclass approach:

- `CommandKind.PROBLEM_REPORT`
- `ProblemReportCommand` containing the body
- `InvalidProblemReportCommand` with instruction/usage or over-limit reason
- A shared report-recognition helper

Use the same helper in normal command parsing and the early application route.

### Routing order

Keep export and onboarding shortcuts intact. Then recognize report intent **before the general pending-action and pending-transaction reads**.

For recognized invalid/bare report commands:

- Return the relevant message immediately.
- Do not read either pending-state model.
- Do not perform lazy expiry cleanup.

For valid reports:

1. Read pending action once using `get_pending_action()`.
2. If an active `confirm_delete_all` was observed, capture its immutable identity and version.
3. Insert through the report repository operation, applying the required OCC invalidation.
4. Return success using the persisted reference.
5. Do not enter normal financial parsing or read `PendingTransaction`.

Unknown input follows existing routing.

`parse_followup()` must defensively reject both valid and invalid report command objects as financial evidence. Edit-prefixed input must retain existing edit validation; it must not recursively submit a report.

## 7. Persistence / Data Model

Introduce `ProblemReport`, table `problem_reports`.

| Field | Definition | Purpose |
|---|---|---|
| `id` | `String(32)`, primary key, generated with `uuid4().hex` | Opaque report identity |
| `line_user_id` | `String(128)`, non-null, indexed | Exact owner |
| `body` | `String(1000)`, non-null | Required problem description |
| `created_at` | Timezone-aware datetime, non-null, UTC | Server receipt/creation time |

Repository validation independently enforces a stripped, nonempty body of at most 1,000 characters before any action invalidation.

### Reference

Display:

```text
PR-{id}
```

The reference:

- Contains no LINE user ID or financial information.
- Uses the full UUID value; no shortening/collision-resolution mechanism.
- Is a locator, not an authentication credential.
- Has no public lookup endpoint or in-bot lookup command.
- Remains identical when an unsent cached reply is retried.

No separate reference column is needed.

### Automatically captured context

Store only:

- Report identity.
- Authenticated LINE user ownership.
- UTC creation timestamp.

The timestamp represents receipt, not necessarily when the reported problem occurred.

**Do not automatically capture application version in Phase 1J.** The inspected source and deployment configuration establish no application-level runtime version contract. Do not substitute a guessed version or the FastAPI package/application default.

Do not capture previous messages, transaction snapshots, pending-state contents, raw webhook bodies, tokens, profile data, or diagnostic dumps.

Users may voluntarily include relevant steps, expected/actual behavior, or impact in the body.

### Repository surface

Provide narrowly scoped operations:

- Insert a report, optionally guarded by an observed Delete All action.
- List reports for an exact `line_user_id`, bounded and ordered deterministically by `created_at DESC, id DESC`, for developer inspection.

No update/status API or individual-report deletion feature.

### Migration

New table only, created through existing `Base.metadata.create_all`.

No changes to `UserFeedback`, existing tables, Alembic, dependencies, or database migration machinery are required.

## 8. Privacy / Delete All / CSV

### Ownership

Reports are **user-owned business data**. They are not anonymous internally: ownership uses the authenticated LINE user ID.

The public reference does not encode that identity.

### Delete All

Extend `UserDataSummary` with `has_problem_reports`.

- A user with reports and no other business data must receive the Delete All confirmation.
- Confirmed Delete All deletes that user's reports in the same transaction as existing user-data deletion.
- Cancellation preserves reports.
- Failed deletion rolls back report deletion alongside all other mutations.
- Another user's reports remain untouched.

Update deletion messages to include reports and feedback in their stated scope.

### CSV

Reports remain excluded. CSV continues to contain only `Transaction` data.

A report-only user receives the existing no-data export reply, and no export token is created.

### Retention

No report TTL or automatic purge is introduced.

The supported deletion mechanism is confirmed Delete All. Do not promise a fixed retention period, automatic expiry, or removal from every operational record or backup.

### Webhook cache

`ProcessedWebhookEvent` remains unchanged and is retained under existing semantics.

Success replies contain the reference, not the report body. Usage and error messages do not echo submitted text. Consequently, this feature does not deliberately copy the report body into the webhook response cache.

The cached reference/acknowledgment may remain after report deletion. It is not proof that the report still exists.

Free text can contain information volunteered by the user; the feature must not claim automatic redaction.

## 9. Pending-State Semantics

| State | Valid report | Bare/malformed/over-limit report |
|---|---|---|
| `PendingTransaction` | Preserve without reading, including identity, contents, expiry, and version | Preserve without reading |
| Active `confirm_delete` | Preserve all columns; no TTL refresh or invalidation | Preserve without reading |
| Active `undo_delete` | Preserve snapshot, identity, version, and expiry | Preserve without reading |
| Active `confirm_delete_all` | OCC-invalidate the exact observed action, then insert atomically | Preserve without reading |

**Reason:** A valid report creates new user-owned data. It therefore follows Phase 1H's mutation rule, rather than Phase 1I's informational preservation rule.

### Expired actions

Valid report handling uses the existing `get_pending_action()` contract:

- Successfully cleaned expired action: continue report insertion.
- Lazy-expiry OCC conflict: return the deterministic retry response; insert nothing.
- Do not reinterpret against replacement state.

Valid reports may therefore clean expired **actions**, but never read or clean an expired **transaction draft**.

Invalid report commands perform neither cleanup.

## 10. OCC / Concurrency

When an active Delete All confirmation was observed, report insertion must first conditionally delete the action using:

- Exact `line_user_id`.
- Exact `action_id`.
- Exact `version`.
- `action_type == "confirm_delete_all"`.
- `expires_at >` current UTC mutation time.

Require either both expected identity/version arguments or neither.

Only a successful conditional deletion permits insertion. A zero-row result raises `PendingActionConflictError`.

The application returns the existing message:

```text
รายการที่ค้างอยู่มีการเปลี่ยนแปลงแล้วครับ กรุณาลองส่งอีกครั้ง
```

The loser must not re-read replacement state, retry automatically, or insert a report.

### Atomicity

Action invalidation, report insertion, and webhook response caching belong to the existing outer transaction.

- Validate before invalidation.
- Flush report insertion before returning success.
- Unexpected insertion/database failures propagate so the outer transaction rolls back.
- Never commit action invalidation separately.

### Required race outcomes

- Two report events observing the same confirmation: one wins; one conflicts.
- Report versus feedback observing the same confirmation: one wins its mutation; the loser creates neither data type.
- Cancellation or confirmed Delete All wins first: stale report insertion conflicts.
- Report wins first: stale cancellation/Delete All cannot consume the old action.
- Action replacement or expiry before insertion: stale report conflicts.
- Distinct events observing no active Delete All confirmation: independent append-only reports are allowed.

This is **not global per-user serialization**. A new confirmation created after a report handler's observation is not retroactively discovered. Phase 1J preserves the existing observation-based concurrency model rather than promising stronger ordering.

## 11. Webhook Idempotency

Reuse the current claim/cache/commit/reply pipeline unchanged.

- Signature verification precedes writes.
- Same `webhook_event_id`: at most one report insertion.
- Already processed with reply sent: skip.
- Already processed with an unsent cached response: resend that exact response and reference.
- Reply failure after commit: retain report and cached response for redelivery.
- Database failure before commit: roll back event claim, report, and action mutation.
- OCC conflict: cache the conflict response; redelivery does not reinterpret it.
- Same report body under different event IDs: separate submissions are allowed.

If a report is later deleted, replay of its original cached event does not recreate it.

No report-table webhook ID or additional deduplication subsystem is required.

## 12. User Isolation

All application/repository report operations use an exact authenticated `line_user_id`.

- Never accept owner identity from the report body.
- Never authorize access by reference alone.
- User-scoped inspection and deletion use equality predicates.
- No teacher-facing or cross-user report retrieval route is added.

Two-user automated coverage must demonstrate:

- A and B can create independent reports.
- A's listing contains no B data.
- A's Delete All removes only A's reports.
- A's submission cannot invalidate B's pending action.
- A's report reference cannot retrieve B's report through any scoped repository operation.

Production cross-user verification remains separately reported.

## 13. Operational Boundary

**Chosen destination: the existing application database only.**

The developer is the proposed operational owner and reviews reports through authorized database access or a private repository session. Inspection is user-scoped and can use the returned reference to identify a report.

No new dashboard, script-based delivery service, notification queue, email, Slack, or LINE staff-response mechanism.

The release prerequisite is confirmation that the developer can actually inspect stored reports in the deployed environment and will review them during the pilot. This plan does not assume an unverified administrative tool already exists.

No response-time commitment is communicated to users.

The external pilot reporting channel remains available, particularly when the bot cannot receive messages.

## 14. Exact Messages

### Bare command / missing separator / empty body

```text
แจ้งปัญหาได้โดยพิมพ์ 'แจ้งปัญหา <ข้อความ>' ครับ ไม่ต้องให้คะแนน
บอกสั้น ๆ ว่าทำอะไร คาดว่าจะเกิดอะไร และเกิดอะไรขึ้นจริง เช่น:
แจ้งปัญหา พิมพ์สรุปเดือนนี้แล้ว คาดว่าจะเห็นยอดสรุป แต่บอตไม่ตอบ
ใช้ตัวเลขสมมติและไม่ส่งรหัสผ่านหรือข้อมูลบัญชีครับ
```

The suggested content is guidance, not mandatory structured fields.

### Over limit

```text
ข้อความรายงานปัญหายาวเกินไป (สูงสุด 1000 ตัวอักษร) กรุณาสรุปแล้วส่งใหม่ครับ
```

### Success

```text
บันทึกรายงานปัญหาแล้วครับ 🐷
รหัสอ้างอิง: PR-{id}
ขอบคุณที่ช่วยพัฒนาหมูตุ๋นครับ
```

No user body is echoed and no review/fix promise is made.

### Conflict

Reuse the existing pending-action retry message exactly.

### Help entry

```text
แจ้งปัญหา: แจ้งปัญหา <ข้อความ> (ไม่ต้องให้คะแนน)
```

Keep the onboarding welcome unchanged.

### Delete All confirmation

```text
คุณกำลังจะลบข้อมูลทั้งหมด (รายการ {transaction_count:,} รายการ, เป้าหมายการออม, ข้อเสนอแนะ, รายงานปัญหา และสถานะที่ค้างอยู่)
การกระทำนี้ไม่สามารถย้อนกลับได้ (บันทึกของระบบบางส่วนจะถูกคงไว้เพื่อป้องกันข้อผิดพลาด)

พิมพ์ 'ยืนยัน' เพื่อลบ หรือ 'ยกเลิก' เพื่อกลับไปหน้าปกติ
```

### Delete All success

```text
🗑️ ลบข้อมูลทั้งหมดเรียบร้อยแล้ว
ระบบได้ลบรายการ เป้าหมายการออม ข้อเสนอแนะ รายงานปัญหา และสถานะที่ค้างอยู่ของคุณทั้งหมด
```

Infrastructure failures retain existing webhook error behavior; do not manufacture a saved-report acknowledgment.

## 15. Test Matrix

| Area | Required coverage |
|---|---|
| Parsing | Exact keyword, surrounding whitespace, spaces/tabs/newlines as separator, preserved internal formatting, no aliases, embedded keyword not intercepted |
| Missing separator | `แจ้งปัญหาใหม่`, `แจ้งปัญหา50`, punctuation-separated input return usage and never enter financial parsing |
| Bare command | No report/draft; subsequent unprefixed input follows ordinary routing |
| Body validation | Empty/whitespace-only rejected; 1 and 1,000 characters accepted; 1,001 rejected; Unicode/emoji length convention |
| Financial isolation | Numbers and financial phrases inside a report never create or complete transactions |
| Typed parsing | `parse_followup()` rejects report command objects; edit-prefixed report text does not submit a report |
| Persistence | Exact body, authenticated owner, UTC timestamp, valid opaque identity, deterministic scoped listing |
| Repository validation | Invalid body or incomplete OCC guard pair rejected before action mutation |
| Schema | Fresh and existing databases gain the new table; repeated `init_db()` is safe; PostgreSQL DDL compiles; existing tables unchanged |
| Pending draft | Active and expired draft columns byte-identical; draft completion still works afterward |
| Delete/undo | Active confirmation and undo columns/snapshots byte-identical |
| Delete All action | Valid report invalidates exact active confirmation; invalid command preserves it |
| Expiry | Existing action cleanup behavior; lazy-cleanup replacement race conflicts without insertion |
| OCC predicates | Wrong owner, identity, version, type, and expiry each reject stale mutation |
| Races | Report/report, report/feedback, report/cancel, report/Delete All, and action replacement; deterministic loser, no reinterpretation |
| Rollback | Insert failure restores invalidated action and rolls back webhook claim; later cache failure rolls back report; Delete All failure restores reports and other data |
| Two users | Exact-user listing, deletion, state isolation, and reference scoping |
| Idempotency | Sent duplicate skipped; unsent response reused with same reference; distinct events accepted; concurrent same-event claim produces one insertion |
| Post-deletion replay | Cached report event cannot recreate a deleted report |
| Signature | Invalid signature causes no report/event/action writes |
| CSV | Report text absent; report-only user gets no export token; existing tokens unchanged by submission |
| Feedback regression | Existing rating validation, data model, pending-state behavior, deletion, and CSV exclusion unchanged |
| Onboarding regression | `follow` and manual onboarding create no reports and preserve report rows/pending states |
| Messages | Exact replies, help discovery, reference formatting, no body echo, LINE length bounds |

Use temporary databases and existing test fixtures; never the real database.

Expected implementation verification:

```text
pytest -q test_problem_reporting.py test_feedback.py test_onboarding.py test_export.py test_app.py test_messages.py
pytest -q
git diff --check
```

Tests have not been executed during this planning session.

## 16. Production Smoke Plan

**All cases begin as NOT PERFORMED.**

### One LINE account

Use synthetic content and a disposable account/data set for destructive checks.

1. Confirm the deployed feature revision and developer inspection access.
2. Check `ช่วยเหลือ` includes the report command.
3. Send bare `แจ้งปัญหา`; receive instructions and no report reference.
4. Submit a descriptive report without a rating; receive a reference.
5. Developer verifies its stored body, ownership, timestamp, and matching reference.
6. Send missing-separator input; receive usage, with no report or financial mutation.
7. Paste 1,000-character and 1,001-character bodies; verify acceptance/rejection.
8. Start an incomplete financial draft, submit a report, then complete the draft.
9. Create delete confirmation, submit a report, and verify the original deletion remains confirmable.
10. Create an undo opportunity, submit a report, and verify undo remains available.
11. Create Delete All confirmation, submit a report, then send `ยืนยัน`; the old confirmation must not delete data.
12. Export existing transactions; report content is absent.
13. On a disposable account, wipe data, create only a report, and verify:
    - CSV reports no exportable data.
    - Delete All offers confirmation.
    - Cancellation preserves the report.
    - Confirmed deletion removes it.
14. Verify rated feedback and manual onboarding still work.

Database inspection is required for persistence/deletion evidence; a LINE acknowledgment alone is insufficient.

### Second account required

- Create reports for A and B.
- Delete A's data.
- Verify B's report remains and is absent from A's scoped inspection.
- Confirm A's report submission does not change B's pending state.

If unavailable, record **NOT PERFORMED — second account unavailable**, with automated coverage separately identified.

### Automated or controlled-environment cases

Do not claim ordinary manual LINE smoke proves:

- Same-event duplicate delivery.
- Concurrent event-claim races.
- OCC interleavings.
- Insert/cache failure rollback.
- Cached reply failure/retry.
- Lazy-expiry replacement races.

Use automated tests or a separately authorized controlled verification environment.

## 17. Non-goals / Deferred Work

- Full ticket management.
- Admin dashboard.
- Report status, assignment, priority, or resolution lifecycle.
- Staff replies or follow-up conversations through LINE.
- In-bot reference lookup.
- Editing or individually deleting reports.
- Screenshots, attachments, receipt/media intake.
- Automatic diagnostics, previous-message capture, raw webhook retention.
- Runtime version infrastructure.
- External integrations and notifications.
- AI triage or summarization.
- Content-based duplicate detection.
- Analytics dashboard.
- Report drafts, multi-step clarification, categories, or mandatory severity.
- New retention/purge infrastructure.
- Global user serialization or idempotency redesign.
- Historical-plan, ExportToken, or legacy direct-delete cleanup.

## 18. Files Expected to Change

**During later implementation, not during this planning session:**

| File | Expected change |
|---|---|
| `models.py` | New `ProblemReport` model |
| `repository.py` | Insert/scoped inspection, `has_problem_reports`, atomic Delete All integration |
| `parser.py` | Typed report commands, shared recognition, follow-up rejection |
| `app.py` | Early report dispatch and OCC conflict handling |
| `messages.py` | Report messages, help entry, deletion scope wording |
| `test_problem_reporting.py` | Focused feature coverage |
| Relevant existing tests | Shared summary construction, deletion message expectations, regression assertions |

No expected change to `database.py` is necessary for this new-table-only design. Verify existing `init_db()` behavior through tests.

No dependency, environment, Render configuration, or LINE transport changes.

`PRODUCT_SPEC.md` and `PILOT_TEST.md` synchronization belongs to a separately authorized documentation step. They remain untouched by this planning task.

## 19. Risks / Open Questions

### Resolved design risks

- **Feedback overlap:** separated by rating-free required narrative, report identity, and distinct inspection.
- **Unstructured content quality:** guidance encourages useful detail; no unsupported completeness classifier.
- **Financial-parser leakage:** recognized report prefixes return through the dedicated route, including malformed forms.
- **Delete All race:** guarded observation-based invalidation, matching Phase 1H semantics.
- **Retention overclaim:** no TTL or complete operational-record erasure promise.
- **Missing version provenance:** version omitted rather than guessed.

### Remaining operational questions

1. Can the developer confirm authorized access to inspect reports in the deployed database?
2. Will the developer own regular review during the pilot, and at what internal cadence?
3. Which existing external pilot channel remains the fallback when the bot is unavailable?

These do not leave the feature's architecture ambiguous, but operational inspection and ownership must be confirmed before release.

The proposed command-prefix policy, exact copy, and full-length opaque reference remain subject to architecture/product review. This draft chooses concrete defaults rather than leaving implementation to decide.

## 20. Acceptance Criteria

Phase 1J is acceptable when:

1. Users can submit a required problem description without giving a rating.
2. Reports are stored separately from feedback with a stable opaque reference.
3. The parser/routing contract is implemented exactly; recognized invalid report input cannot become financial evidence.
4. Valid reports preserve drafts, active single-delete confirmations, and undo opportunities.
5. Valid reports atomically invalidate the exact observed active Delete All confirmation; OCC losers create nothing and receive cached deterministic retry responses.
6. Same-event retries never create duplicate reports or new references.
7. Confirmed Delete All includes report-only users and deletes only the requesting user's reports.
8. CSV remains transaction-only.
9. Unexpected failures cannot commit partial report/action mutations.
10. Two-user automated coverage and Phase 1H/1I regressions pass.
11. The developer can inspect reports and accepts operational ownership.
12. Production smoke results distinguish observed passes, unavailable cases, and automated-only evidence.
13. No ticket lifecycle, additional delivery infrastructure, or unrelated cleanup is introduced.
