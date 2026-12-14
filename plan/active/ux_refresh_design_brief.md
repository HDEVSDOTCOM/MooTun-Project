# MooTun UX refresh + roadmap: design brief

Status: APPROVED by the owner 2026-12-13. Read this before any work driven by the per-phase `/goal` prompts in `plan/active/ux_refresh_goal_prompts.md`; they cite this file by section number.

## 1. Owner decisions (2026-12-13)

| Topic | Decision |
|---|---|
| Scope vs ป้านวล rule | Keep structure (tabs, block order, edit/delete flows); change the look freely; new blocks allowed |
| Direction | Bold colour blocks; only the hero card takes a tab tint (สรุป pink, วิเคราะห์ plum, การออม mint); brand pink stays primary action; the pig speaks |
| Dark mode | Cocoa-plum; follow system, light fallback, toggle ระบบ/สว่าง/มืด |
| Expense colour | True red, distinct from brand pink; sign + label always |
| Widgets | Calendar + vs-last-month line; pig greeting + insights; centre + on every tab + quick actions; streak + checklist |
| Chat vs Mini App | Chat first (Flex dashboard); Mini App for edit, settings, deep views |
| AI parsing | Claude Haiku, opt-in, only after rules fail, proposes → user confirms |
| Keywords | Learned per-user keywords from edits + strict typo match, before AI (proposed, owner approved) |
| Time | Optional explicit time of day (proposed, owner approved) |
| Custom categories | On top of the 14 defaults (proposed, owner approved) |
| Accounts | Wallets with balances, single-row transfers, debt negative |
| Google | Share a Sheet with the bot's service account; append-only ledger; link challenge |
| Goal prompts | One `/goal` prompt per phase, each ≤ 8,000 chars, in Thai, same layout as TripFund's `docs/UI-REFRESH-GOAL-PROMPTS.md` |

## 2. Phase order

1. **Visual foundation + dark mode**: pilot on สรุป, owner sign-off (G1), then all tabs. Answers the critique; tokens, icons and hues feed every later phase, chat cards included.
2. **Chat dashboard + shared read models**: owner wants LINE chat first, so it ships before Mini App widgets; daily totals, streak and insight rules are built here once.
3. **Mini App engagement**: reuses Phase 2 read models.
4. **Smarter input** in four committed sub-steps (time → learned keywords → typo → AI), the AGENTS.md invariant change only in 4d.
5. **Custom categories**: uses the Phase 4 lexicon path and Phase 1 icons.
6. **Accounts**: biggest schema change, after categories.
7. **Google Sheets sync**: last, so its columns (time, category, account) are stable.

A design review of the first draft led to: hero-only tint, light fallback plus device QA for the theme,
dark expense moved off pink, Flex payload checks with a fallback, AI opt-in plus a hard deadline,
the Sheets outbox committed in the same DB transaction, a link challenge, RAW cell values, Phase 4 split
into gated sub-steps, written contracts before migrations, single-row transfers, and the chat dashboard
before Mini App widgets. The quick action is labelled "ส่งออก CSV" to set it apart from the later Sheets sync.

## 3. Why it blends (seen in code)

- Every block is the same `Card` (white, 1px line, rounded-2xl, `text-lg` title): `frontend/src/components/ui.tsx`.
- Canvas `#f8f5f1` vs card `#fffdfb` barely differ (`index.css`); only weights 400/500 load (`main.tsx`).
- Category bars grey except the top one; expense amounts plain ink (`TransactionRow.tsx`, `Summary.tsx`, `Analysis.tsx`).
- No icons in rows or category lists; dashed dividers in nearly every card; all buttons look alike.
- Chart colours hard-coded in `charts.ts`; shadows hard-code `rgba(43,34,38,…)`.

## 4. Reference patterns (images in `ref-fintech/`, local and gitignored; source `C:\Users\heart\Downloads\ref Mootun.rar`)

| Pattern | Ref | Use in MooTun |
|---|---|---|
| Hero card, nested stat tiles | Cleo Budget 1, PayPal Home 2–4 | สรุป balance; วิเคราะห์ and การออม heroes |
| Big bold amount, smaller decimals | Aave 92, Cleo | every amount |
| Per-category icon chip with own hue | Neo 341, Cleo 2–6 | rows, category lists, pickers |
| One stacked share bar + legend | Stake Manage 3–4 | category share on สรุป |
| Solid-active pill tabs | Cleo | replaces grey Segmented |
| Quick-action tiles | Stake Manage 2, X 699 | จดจ่าย / จดรับ / ออม / ส่งออก CSV |
| Raised centre add | PayPal Home | TabBar |
| Daily spend calendar | Origin Spending 1, 5 | Analysis + chat |
| Cumulative vs last month (dashed) | Origin Spending 2–4, Revolut 48 | Analysis |
| ↗/↘ delta pills | Perplexity 273, Quicken 5 | month vs last month |
| Insight card + time greeting | Cleo Budget 1, Expensify 88 | pig insights |
| Checklist "1/3", streaks/achievements | Cleo Budget 2, Expensify 88, Quicken 6 | first run, streak |
| Goal card "this month / left" | Quicken Dashboard 4 | การออม |
| Illustrated empty states | Monzo 99, Quicken 1 | pig art |
| Dark surfaces lift per layer | Revolut Web 48 | dark theme |
| Skip | Origin mono uppercase labels, PayPal promo cards, Shopify floating nav | — |

## 5. Tokens (starting values; verify AA on the real surface)

- Light: canvas `#F3EEE9`, card `#FFFFFF`, inset `#F8F4F0`, ink `#2B2226`, ink-2 `#5F5459`, muted ≥4.5:1 on canvas, brand `#D81B72`, income `#1F9E74` (text `#167A4E`), expense fill `#E5484D` (text `#C62F35`).
- Dark (cocoa-plum): bg `#1A1216`, card `#251A20`, card-2 `#30232A`, ink `#F3E9EE`, ink-2 `#CDBFC6`, brand `#FF5A9E`, income `#4FD1A1`, expense `#FF6B6B`.
- Heroes: สรุป pink (white text, white/90 tiles with ink), วิเคราะห์ plum `#4A2340` (white text), การออม mint `#CDEFE0` (ink `#12402F`); dark variants toned down, AA checked.
- Category hues: expense avoid red, pink, green (อาหาร orange, เดินทาง blue, ที่พัก teal, บิลและบริการ slate, การศึกษา indigo, สุขภาพ cyan, ชอปปิง violet, บันเทิง amber, อื่นๆ grey); income in the green–teal family but distinguishable. Each hue has light/dark and soft-chip variants.
- Type: IBM Plex Sans Thai 400/500/600/700 only; amounts 700 with satang at ~0.6em; titles 600; line-height ≥ 1.6.

## 6. Components

HeroCard, Card, InsetTile, Pill (segmented), Button tiers (primary pill, tonal, ghost, danger), CategoryIcon, Amount (sign, colour, bold, small satang), DeltaPill (arrow + Thai words), ShareBar, EmptyState (pig + line + action), InsightCard (pig avatar), StreakChip, ThemeToggle.

## 7. Insight rules (deterministic templates, no LLM)

Top category vs same day last month; days since last entry; month pace projection labelled as an estimate; savings goal pace (existing `pacePlan`); streak milestones (3, 7, 30 days).
First-run checklist (3 items, all derived from data): first entry, savings goal set, logged 3 days in a row.

## 8. Contracts to settle in writing before each migration

- Time: explicit clock times only ("14:30", "บ่าย 2"); part-of-day words set none.
- Learned keywords: key = normalized description; latest correction wins; per-user cap; clearable in ตั้งค่า.
- Typo: candidates = taxonomy keywords + user lexicon; exactly one within distance 1; keyword ≥ 4 chars; never amounts or direction words.
- Categories: rename rewrites rows in one transaction; delete moves rows to อื่นๆ / รายรับอื่นๆ after confirm.
- Accounts belong to one LINE user. The main cash account is named บัญชีหลัก and is created on the first account or transaction write. Read-only views can show it before the row exists. Its name and kind are fixed, and it cannot be archived or deleted individually. Existing transactions keep their original IDs and values. A null source always means main, including on legacy rows.
- Names are trimmed, NFC-normalized, limited to 40 characters and unique for the owner, ignoring spaces and case. Account kinds are cash, savings, debt and other. Icon, color and opening balance can be edited. Opening balance defaults to zero and is stored as signed integer satang. Debt opens at zero or below, and the other kinds open at zero or above.
- The balance is opening balance plus income minus expenses minus outgoing transfers plus incoming transfers. Paying with a debt account reduces its balance. Repaying debt is a transfer into that account. Balances reflect recorded activity and may cross zero. The existing savings goal remains independent.
- A transfer is one positive-amount transaction with distinct source and destination accounts. Both must belong to the owner. The source uses `account_id` and the destination uses `to_account_id`. Both sides change together on create, edit, delete and undo. Transfers appear in transaction history and CSV. Income and expense totals, categories, recording streak and insights exclude them.
- Owners can archive and reopen non-main accounts. Archive hides the account from new transaction choices and retains its history and balance. An existing transaction can retain an archived account on the same side when edited. Confirmed removal deletes an unused account and archives an account with transactions or a live undo snapshot on either side. Undo restores the original account IDs even if an account was archived after deletion. Delete All removes accounts, transactions and undo actions together under the existing channel and version rules.
- CSV keeps every existing column in its original position and appends บัญชี and บัญชีปลายทาง. The source shows the current account name, with บัญชีหลัก for a null source. The destination is blank for income and expenses. A transfer's type is โอน, and its amount appears once.
- AI: opt-in consent stored; send only text, Bangkok date, category (later account) names; never LINE IDs; measured deadline; timeout = normal unresolved reply; confirm uses the pending draft and OCC; caps; kill switch; no message text in logs.
- Sheets: link challenge code typed into the sheet; tab "MooTun"; never overwrite an existing header; RAW values; event key column; outbox in the same transaction; bounded drain in the request budget and from cron; lease/backoff; skip keys already present; unlink drops the queue; nickname opt-in.

## 9. Stop gates

G1 สรุป pilot sign-off · G2 LINE iOS/Android device checks · G3 rich-menu deploy (owner, not a dry run) · G4 Vercel env vars (`ANTHROPIC_API_KEY`, `GOOGLE_SERVICE_ACCOUNT_JSON`) · any failed check or uncovered decision.
