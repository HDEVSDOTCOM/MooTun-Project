# MooTun UI and motion refresh: shared brief

Status: approved by the owner 2026-12-16. Every `/goal` prompt of this refresh reads this file first and cites it by section number. It comes from a read-only audit of the five Mini App tabs on commit `602641d`.

## 1. Owner decisions (2026-12-16)

| Topic | Decision |
|---|---|
| Hero cards | Use the plum hero on วิเคราะห์ and the mint hero on การออม (both already exist in `HeroCard.tsx`) |
| Block order | May change on สรุป, วิเคราะห์ and ตั้งค่า. This replaces "keep block order" in `ux_refresh_design_brief.md` §1 |
| ตั้งค่า | Group the 11 cards and fold the chat command list. No feature is removed |
| Expense red | Stays on amounts and รายจ่าย labels. Headings go back to the normal ink colour; category charts use category colours |
| "คงเหลือเดือนนี้" | Becomes "สุทธิเดือนนี้" in the Mini App, and "สุทธิ" in the chat summary card and its altText. The welcome pictures and `WELCOME_CARDS` keep their wording for now |
| Merge gate | Phases that change how the app looks stop for the owner's approval. Phases that change behaviour only merge by themselves once every check passes |

## 2. Must keep

- Five tabs, the raised + in the centre, and the edit and delete flow (two taps to delete, undo by chat)
- Thai copy in the formal voice of `AGENTS.md` ("Chat copy"), and the LINE Mini App context
- Cocoa/plum dark theme, brand pink, and the difference between brand pink and expense red
- System, light and dark theme choice; pig mascot and insight card
- No API, database, migration or new package. The only Python edits are the wording in Phase 5
- It is a tool people open for a few seconds, many times a day. Never a landing page

## 3. Phases

| # | Phase | Gate | Status |
|---|---|---|---|
| 1 | Groundwork, touch and navigation | automatic | done 2026-12-16, Vitest 311 in 38 files; leftovers in the note below |
| 2 | Never lose work | automatic | done 2026-12-16, Vitest 356 in 40 files; leftovers in the note below |
| 3 | Steady data | automatic | done 2026-12-16, Vitest 381 in 42 files; numbers and leftovers in the note below |
| 4 | One visual language, readable at any size | owner | done 2026-12-16, approved by the owner, Vitest 416 in 46 files; numbers and leftovers in the note below |
| 5 | Answer first: สรุป and วิเคราะห์ | owner | done 2026-12-16, approved by the owner, Vitest 437 in 48 files; numbers and leftovers in the note below |
| 6 | การออม and ตั้งค่า | owner | done 2026-12-16, approved by the owner, Vitest 451 in 50 files; numbers and leftovers in the note below |
| 7 | Motion | owner | done 2026-12-17, approved by the owner, Vitest 499 in 52 files; numbers and leftovers in the note below |
| 8 | Unseen screens and real phones | owner, on devices | done 2026-12-17, merge approved and phone checklist passed by the owner, Vitest 548 in 55 files; numbers and leftovers in the note below |

Phase 1 leftovers: not tried inside LINE on a real phone (phase 8). Segmented controls, the sheet's close button, the quick-day chips, retry buttons and the TripFund link have no pressed state (not in §4's list). The category and start-page radio groups do not have the arrow keys yet.

Phase 2 leftovers: hiding was tested by simulating `document.hidden`; a real hide inside LINE is for phase 8. The savings, goal, feedback, category and account forms still lose typed text when the app hides, and savings progress with a changed amount after a lost answer gets a new `request_id`. The phone's Back button is not guarded: it closes the edit sheet without asking and leaves the add sheet open. The selected calendar day on วิเคราะห์ is not remembered.

Phase 3 results (preview, 375x812, `&delay=1200`): layout shift on loading สรุป 0.134 -> 0.005 in each of three runs, on loading วิเคราะห์ 0.239 -> 0.005; page height during a calendar month change on วิเคราะห์ 2696 -> 2176 -> 2696 before, 2696 throughout now. At rest 60 full-page pictures (5 tabs, 3 widths, 2 themes, 2 scenarios) are identical to those before.

Phase 3 leftovers: ตั้งค่า still shifts 0.066 on load, because the AI and Google Sheets cards only appear once the server says they are on (phase 6). The notice after adding savings pushes the goal card down 62 px (phase 6). The add sheet shrinking to its "saved" note is a jump of the sheet, not the page (phase 7). After the app was hidden, the add sheet shows its placeholder until the categories are read again; the draft is kept.

Phase 4 results (preview, 375x812): satang 8.4 -> 12 px; hero amount at 130% 33.8 -> 38.7 px (36.4 at 100%) and tiles 17.5 -> 26 px; at 200% no word of a label, heading or button splits and no page scrolls sideways at 320 or 375 px, also with amounts of a billion baht. สรุป, การออม and ตั้งค่า are as tall as before at 100%; วิเคราะห์ grew 42 px (category icons). Layout shift on load 0.005 on the four tabs measured. Every changed colour pair passes (text from 5.27:1, shapes from 3.91:1).

Phase 4 leftovers: large text was simulated with the root font size, not on a phone (phase 8). An amount of zero is signed too ("−฿0.00"), as สรุป already did. Amounts inside sentences ("ถึงวันนี้ใช้มากกว่าเดือนก่อน ฿2,692.25", the savings pace) are plain text. A name longer than three lines is cut in a row and shown whole in the edit sheet. An income bar under 4 px tall looks solid; its place beside the expense bar and the list below still tell it apart. The categories sheet in ตั้งค่า still shortens long names.

Phase 5 results (preview): at 375x812 the hero ends at 377 px on สรุป and 290 px on วิเคราะห์, above the tab bar at 755, in all three scenarios; at 320 px at most 360 and 302. Main bundle 566.11 -> 567.55 kB, Chart.js only in the Analysis chunk (179.16 -> 182.70 kB). `?section=categories` lands with the card 16 px from the top at 320 and 375 px, also with `&delay=1200`. All 85 chat cards pass LINE's validator. Layout shift on load 0.004, except สรุป full 0.038 (preview never remembers a finished checklist, so its place is held and then given up) and วิเคราะห์ new 0.052 (one category where six are held).

Phase 5 leftovers: someone with no records last month still reads "ถึงวันนี้ใช้มากกว่าเดือนก่อน" in the app, while the chat card says there is no data (owner's choice 2026-12-16). A month that holds only transfers counts as one without records, because the monthly API sends no count. The tapped day on the cumulative chart has no keyboard way in; the table and the calendar stand for it. Not tried inside LINE on a phone (phase 8).

Phase 6 results (preview): ตั้งค่า at 375 px 4237 -> 2167 px, the same way measured; 2171 px simulated as in LINE with the CSV row, 2262 px with the CSV row outside LINE. Layout shift on loading ตั้งค่า 0.071 -> 0.005, on loading การออม at 320 px 0.096 -> 0.004. At 375x812 the "เพิ่มเงินออม" button ends at 706 px, above the tab bar at 755. `?section=ai` and `?section=sheets` land 16 px from the top at 320 and 375 px, also with `&delay=1200`. The bar is at least 5:1 on mint and 6:1 on its track. Main bundle 567.55 -> 571.23 kB; Chart.js still only in the Analysis chunk.

Phase 6 leftovers: with a linked sheet ตั้งค่า is about 2540 px, and its rows below the sheet move only the first time a device opens it: fixed 2026-12-16 by remembering the height of that part (shift 0.005 from the second time on, in all four sheet states at 320 and 375 px). The goal, savings and feedback forms still lose typed text when the app hides (phase 2 note). The privacy text now also says the browser remembers how the screens are shown (the finished checklist, the start page's step, that height). Not tried inside LINE on a phone (phase 8).

Phase 7 results (production build with the preview data, headless Chromium at 375x812, CPU slowed 4x, three runs): no frame over 16.8 ms (one 60 Hz tick) in the sheet exit by X and after a save, the hero fade, the savings bar and the pig. The rise on opening the app has one 33 ms main-thread frame while the page loads; about 20 frames still reach the screen in its 330 ms. In the slower dev build the exit after a save also drops to 50 ms twice. At rest the five tabs (3 widths, 2 themes, 2 scenarios) are pixel for pixel as before, except the edges of the text on สรุป, which no finished animation keeps on its own layer any more. Main bundle 571.91 -> 575.11 kB; Chart.js still only in the Analysis chunk. The audit's critical finding (sheets vanished without an exit) and its important ones (800 ms hold, values that jumped, the rise on every visit and below the first screen) are fixed.

Phase 7 leftovers, none of them in §5: the sheet snaps from the height of the form to that of the "saved" note in one frame; the question about discarding closes without an exit; the start page's steps still rise; the chips, the segmented controls and the colour pickers keep 150 ms. The phone's Back button during an exit leaves the page as usual, since the sheet is already closed. Whether VoiceOver and TalkBack stay quiet while the bar moves (`aria-valuetext` holds its end) and the frame rate on a real phone are not tested (phase 8).

Phase 8 results. Phones: the owner went through the 15-step checklist on the live app and reported every step passed (rich menu, chat card and calendar links, title bar, safe areas, press feedback, keyboard, date picker, leaving LINE while typing, largest font, dark mode, reduced motion, screen reader). Models and system versions were not recorded. Preview: 86 scenes in 9 settings (320, 375 and 768 px, light and dark, 130%) have no sideways scroll, console error, contrast failure or unlabelled control. Against §4: scroll after a tab switch 900 -> 0 px in 7 of 7; height during a month change 2696/2176/2696 -> 2825 throughout; layout shift on loading สรุป 0.128 -> 0.046 (the preview's checklist, see phase 5) and at most 0.005 on the other tabs; satang 8.4 -> 12 px; tab labels on one line at 130% and 200%; heights สรุป 2058, วิเคราะห์ 2825, รายการ 2280, การออม 851, ตั้งค่า 2167 px; calendar cell still 34 x 44 px at 320. No motion added. Main bundle 575.11 -> 581.69 kB; Chart.js still only in the Analysis chunk.

Phase 8 leftovers: an amount added to the savings goal whose answer was lost, then changed before the retry, could be counted twice (phase 2 note): fixed 2026-12-17 with `replaces` (AGENTS.md). Not tried on a phone: the retry button of a connection that hangs, the retry after a lost answer, the trip to Google Sheets and back, the start page, and the frame rate as a measured number. the goal, savings and feedback forms lose typed text when the app hides (owner: leave it). Rating stars are 41 px wide at 320 px. A failed วิเคราะห์ shows four retry boxes. A nine-digit amount scrolls inside its field at 320 px and 130%. The phone's Back button is not guarded.

Run them in this order, one session each. Phase 7 needs 3 (an element that unmounts cannot animate) and 5-6 (final layout). Phase 2 needs the preview switches from Phase 1.

## 4. Measured facts (preview, 375x812 unless noted)

| Fact | Value |
|---|---|
| Tests before Phase 1 | Vitest 281 passed in 33 files |
| Scroll after switching tab | stays at 900 px in 7 of 7 switches; the new tab opens mid-page |
| No pressed state | 5 tabs, +, 3 shortcut tiles, calendar days, checklist rows, account rows |
| Month change on วิเคราะห์ | page height 2696 -> 2176 -> 2696 px; the comparison card unmounts |
| Layout shift on สรุป load | 0.128, caused by the insight block arriving late |
| Page heights | สรุป 1991, วิเคราะห์ 2696, รายการ 2289, การออม 870, ตั้งค่า 4237 px |
| Satang text | 8.4 px in 11 places on สรุป |
| Root font +30% | "การออม" tab label wraps; hero tile amounts shrink 20 -> 17.5 px. At 200% Thai words split inside a syllable |
| Contrast | every text token pair checked passes 4.5:1 (lowest 4.52); red and green bars differ only 1.12:1 in luminance |
| Calendar cell at 320 px | 34 x 44 px |

## 5. Motion values (approved thesis)

Thesis: motion only confirms a touch or shows which value changed; it never decorates and never makes the user wait.

| Moment | Value |
|---|---|
| Press on +, shortcut tiles, buttons | scale 0.96-0.98, 100 ms |
| Press on tabs, calendar days, list rows | colour only, 100 ms, no scale |
| Sheet enter | keep 320 ms `--ease-out`; backdrop 200 ms |
| Sheet exit | 180 ms ease-in, translate and backdrop fade |
| Hold after a successful save | 500 ms (was 800), then exit. A delete with the undo note keeps 1600 ms |
| Savings bar, old -> new | 500 ms ease-out, only when the same goal's saved amount grew |
| Hero amount | 180 ms cross-fade, only when the number changed for the same month |
| Goal reached | the celebrating pig appears once, 300 ms, no loop |

Never add: slides between tabs, counting numbers, looping mascots, scroll reveals, staggered lists, charts that redraw on every visit. `prefers-reduced-motion` turns all of it off and the result still appears.

## 6. Traps found in this code

1. **Tailwind 4 press scale.** `active:scale-*` sets the CSS `scale` property, but `ui.tsx`, `MonthPicker.tsx` and the rating stars list `transform` in `transition-[...]`, so the press snaps. Name `scale` in the list.
2. **`useMe` and old data** (`session.tsx`). Settled in phase 3: the same path keeps its data and sets `refreshing`, another path shows nothing (AGENTS.md, "Steady data"). A form opened on kept data can send old values back; hold it while `refreshing`.
3. **Remount keys.** Removed in phase 3. Do not bring a `key={...revision}` back: it throws the old data away.
4. **Privacy rule.** When the app hides, `session.tsx` drops every rendered money value. Never weaken it: no money or typed text in `localStorage` or `sessionStorage`. Memory-only drafts are the accepted pattern (`EditSheet.tsx` `open`, `Start.tsx` `drafts`), and they are forgotten when the sheet unmounts while the page is visible.
5. **Duplicate rows.** Hiding the app does not cancel a write (`sendMe` has no signal), so an add whose answer was lost may already be saved. Phase 2 settled this in `AddSheet.tsx` `store()`; keep it. Settle the first payload with its own `request_id` before sending anything else.
6. **Chart.js must stay lazy.** `comparisonCaption` lives in `CumulativeChart.tsx`, which imports the chart. Move it to a module without chart imports before using it on สรุป.
7. **`Amount` sizing.** Its `fit` maths uses the glyph widths of the bold face and the satang size. Change them together (AGENTS.md, "One look everywhere").
8. **Insight advice is plain strings** shared with the chat card. Do not parse the text, and do not edit `insights.py`.
9. **Links that must keep working:** `/analysis?section=categories` (rich menu), `/transactions?date=`, `?edit=`, `?ai=`, `/settings?section=ai` and `?section=sheets`. A query change with `replace` is not a page change.
10. **Preview dates are fixed** at 13 December 2569 (`dev/fixtures.ts`). Pass "today" into date helpers and test them directly.
11. **CSP** is `style-src 'self'`: no `<style>` tags or inline style attributes in HTML. React's `style` prop is fine.
12. **`BrowserRouter`** has no `<ScrollRestoration>`; it needs a small hook.

## 7. How every phase works

1. **Start.** Read `AGENTS.md` and this file, then look at the real code before planning. `git status` must be clean. Create the branch named in the prompt. Record the baseline: `npm test --prefix frontend` and `npm run build --prefix frontend`, plus `pytest -q` when Python changes.
2. **Skills.** `genjutsu:cast` is the main skill and §5 is its validated thesis, so treat its thesis and preview gates as answered, do not propose `bunshin`, and skip its feedback link. `design-motion-principles` is the reviewer: audit mode with `--terminal`, weighted Emil first, Jakub second, Jhey only for the goal-reached moment. Use `motion-design` only for a moment that §5 does not cover. No skill may install a package, write a report into the repo or overrule this file. If a skill is missing, say so and carry on.
3. **Build in parts.** One commit per lettered part, tests with it. Change a test only when the prompt changes that behaviour, and say which and why. Never delete or loosen a test to get a pass.
4. **Check by looking.** Use the `miniapp` preview at 320, 375 and 768 px in light and dark, plus 375 px with the root font at 130%. Read the console. Measure what the prompt asks for and report the number. Preview writes never leave the browser.
5. **Before merging.** Tests and build pass, the count is not below baseline, and Chart.js is still outside the main bundle. Run `code-review` on the branch diff and fix what is real.
6. **Gate.** "Automatic" phases then merge and push. "Owner" phases first show before and after pictures of each changed screen, light and dark, and ask with `AskUserQuestion` (approve, change, or stop). Without a clear approval, do not merge.
7. **Finish.** Update the status in §3 with the date, the test count and anything left over, update `AGENTS.md` where behaviour changed, then commit, merge and push by the owner's global git rule. Confirm the GitHub checks are green.
8. **Stop and ask** in Thai when a decision is not covered here, when a test outside the phase breaks, or when the work would need an API, database or package change.

## 8. Known limits

- An edit let go when the app hid can reach the server after a newer edit and overwrite it. Only a version check on the server would stop that.
- The real phones were tried once, by the owner, on 2026-12-17. What that checklist did not cover is in the phase 8 leftovers (§3).
- Left out on purpose: the streak appears both as a chip and as an insight line, because the insight text is shared with the chat (§6.8).
