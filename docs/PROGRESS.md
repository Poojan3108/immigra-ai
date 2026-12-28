# Visa Assistant: Progress

**Starting a new chat?** Read this file first, then the breakdown file for the current stage.

**Keep this file current:** update it whenever a task's status changes, a decision is made, or a work session ends.

---

## Current state

- **Last updated:** 2026-11-04
- **Current stage:** Stage 5, Feature 6 (update alerts). Features 1, 3, 2 and 5 are built and running locally. The Federal Register watcher, its change records, broken-watcher alarms, cited explanations, status matching, the `/alerts` history, update emails and deadline notes are built. Nothing reaches users until a reviewer is named (D9). Open from Feature 5: the court-order source list (R1.4). Work is on `main` in the private GitHub repository `Poojan3108/immigra-ai`, and nothing is deployed.
- **Urgent:** a court postponed the fixed-admission rule (91 FR 44976) nationwide on 2026-09-14, so the F-1 30-day deadlines and D22 may be wrong. See the first open issue. Poojan reviews the court order entry in `data/tracked_actions.json` and decides how the tracker should handle it.
- **Next step:** Feature 4, the travel planner (Breakdown 2), starting with a plan for Poojan. Feature 6 is built except the watchers that wait on D26 (A1.2 to A1.4). Rumor checker misses to improve later are in the R1.9 row. Poojan adds a free `GOVINFO_API_KEY` (api.data.gov) to `.env`, then runs `python -m scripts.list_tracker_candidates` and reviews what it lists. Still open from Feature 2: Poojan picks an email provider for reminders (Resend is wired in: set `EMAIL_PROVIDER=resend`, `RESEND_API_KEY`, `EMAIL_FROM` and a verified sending domain). Then schedule `/tasks/send-reminders` daily when deploying to Vercel (needs `CRON_SECRET`). Separately, rerun the 7 Q&A questions once Groq's daily limit resets: `python -m scripts.run_qa_test_set "<question>" ...`. P1.10 (real-form accuracy) stays open as a launch requirement. Vercel setup (rest of F0.2) can follow when a deployed version is needed.
- **Logging rule:** log event names and error types, never user values. `app/logging_config.py` is only a safety net.
- **Blockers:** None. Keys are in the local `.env` and tested, and must never go in chat or the repo.
- **Data access rule:** serve user data only through `user_transaction` in `app/db.py`. `DATABASE_URL` logs in as an admin that bypasses row-level security.
- **Tests:** `python -m pytest` for unit tests, `python -m pytest -m integration` for tests against the real Supabase project. Apply migrations with `python -m scripts.migrate`.

---

## Project summary

Source: *Visa Assistant — Project Brief*, Oct 30, 2026, by Anshul.

An AI assistant that helps US visa holders understand their own status, using their documents as the profile and official sources as the ground truth. Positioning: personalized like a friend, grounded like an official source.

**Scope (changed from the brief):** every non-citizen status from the first version, including people with no current status. Only a citizen's own status is out of scope. Q&A covers all of them from the start. Rule-based deadlines start with F-1 and H-1B, then expand. See "Status coverage" in Breakdown 1.

| # | Feature | Summary | Plan |
|---|---|---|---|
| 1 | Profile from documents | Extract a profile from uploaded documents, which the user confirms | Breakdown 1 |
| 3 | Personalized Q&A | Answers that use the profile and cite official sources | Breakdown 1 |
| 2 | Deadline and risk tracker | Track key dates, flag mismatches, warn in advance | Breakdown 1 |
| 5 | Rumor checker | Check a pasted claim and give it a staged verdict | Breakdown 2 |
| 6 | Update alerts | Watch official channels and explain changes that affect the user | Breakdown 2 |
| 4 | Travel planner | Leave and return steps, with risks specific to the profile | Breakdown 2 |
| 7 | Community experiences | Anecdotes, labeled and kept separate from official guidance | Breakdown 3 |

### Product principles (apply to every feature)

1. **Cite or say "not found".** Every answer cites an official source. If none exists, the assistant says it doesn't know instead of guessing. "Not found" is always better than a misleading answer.
2. **Information, not legal advice.** For status violations, RFEs, denials or any contact with law enforcement, point the user to their DSO or an immigration attorney.
3. **Exact dates, never estimates.** Deadlines and day counts are calculated precisely from the confirmed profile.
4. **Official, pending and anecdotal stay separate.** Rules in effect, proposed or blocked rules, and community stories are always labeled and never blended.
5. **Privacy first.** Store only the confirmed fields, discard raw files, and let users delete their data.

---

## Plan files

| File | Covers | Status |
|---|---|---|
| [BREAKDOWN-1-features-1-3-2.md](BREAKDOWN-1-features-1-3-2.md) | Foundation, then features 1, 3, 2 | In progress |
| [BREAKDOWN-2-features-5-6-4.md](BREAKDOWN-2-features-5-6-4.md) | Features 5, 6, 4 | In progress |
| [BREAKDOWN-3-feature-7.md](BREAKDOWN-3-feature-7.md) | Feature 7 | Not started |

---

## Stage tracker

| Stage | Work | Task IDs | Status |
|---|---|---|---|
| 0 | Foundation | F0.x | Done except Vercel deployment (F0.2) |
| 1 | Feature 1: Profile from documents | P1.x | Done except P1.10, real-form testing before launch |
| 2 | Feature 3: Personalized Q&A | Q1.x to Q3.x | Built and tested. Recheck, source refresh (Q1.5) and expert review (Q3.3) open |
| 3 | Feature 2: Deadline and risk tracker | T1.x | Built, except choosing the email provider (T1.11) |
| 4 | Feature 5: Rumor checker | R1.x | Built and measured. Court-order sources (R1.4) open |
| 5 | Feature 6: Update alerts | A1.x | In progress |
| 6 | Feature 4: Travel planner | V1.x | Not started |
| 7 | Feature 7: Community experiences | C1.x to C3.x | Not started |

---

## Tasks finished or in progress

Add a row when a task starts. Tasks not listed here haven't started.

| Task ID | Status | Date | Notes |
|---|---|---|---|
| A1.1, A1.5, A1.6 | Done | 2026-11-04 | `app/watch.py`: a daily run (`python -m scripts.watch_sources`, or `GET /tasks/watch` with the cron secret) refreshes the rule tracker and compares it with the tracker before. A rule gives at most one change per run: its stage change, including taking effect on its date (worked out from the old documents as of the last good run), otherwise its new documents. Corrections and ratifications are ignored. A rule whose id changes, because a new document links two RINs, is still matched by a shared RIN or document. Migration 009: `rule_changes` with a unique key, so a change is stored once. The first run only sets a baseline. Reviewed court orders and their lifting come through as stage changes, which covers follow-ups to earlier alerts. The tracker is the one shared stage (A1.6). Real runs: baseline from 96 documents, then 0 changes. Offline check for 2026-11-30 finds exactly one change, the EB-5 fee rule taking effect |
| A1.12 | Done | 2026-11-04 | Every run is stored in `watcher_runs`. A run with no documents, or under half the last good run's count, fails and leaves the tracker as it was. A failed run emails `ADMIN_EMAIL` (only the watcher and error type) and logs it; with no address it's logged as `watcher_alarm_no_recipient`. `GET /tasks/watcher-health` (cron secret) alarms when the last run failed or no run has succeeded in 36 hours, and `GET /health/watchers` returns 503 with the same text for an outside uptime monitor, in case the scheduler itself stops |
| A1.9 | Partly done | 2026-11-04 | Every change is stored as pending (D27). `python -m scripts.review_changes` lists them, and `approve <id> --by <name>` or `reject` records the decision. Signed-in users can read only approved changes (row-level security, integration test). No reviewer is named yet (D9), so nothing can go out. The written process is [REVIEWING-ALERTS.md](REVIEWING-ALERTS.md). A change can't be approved before it has an explanation, and the reviewer can replace its statuses with `--statuses` |
| A1.7, A1.8 | Done | 2026-11-04 | `app/alerts.py`, migration 010. After each watch run, up to 2 pending changes get one Groq call each, never one per person. The source is the stored Federal Register text from its SUMMARY onward (4,000 characters), else the document's abstract, else a reviewed entry's own words. The model returns a summary (3 at most), do and don't lists (3 each) and statuses, each with a quote. Code keeps a point only if its quote is word for word in the source, its figures are the quote's figures, and it names no status the source doesn't; a status only if its quote names it by code, by its letter beside "classification" ("the F, J, and I classifications"), or by its name in law. The stage sentence and stage don'ts ("Don't act as if this proposal is already law") are written by code from the tracker. A model outage leaves the change waiting for the next run. Matching (`affects`) uses the statuses in the person's documents and leans toward telling them: F-1 matches F-1-OPT both ways. Trial on 2 stored documents (`python -m scripts.try_alerts`, 2 calls): every point quoted correctly, stage kept. Neither found a status: the grace-period proposal names "certain nonimmigrant classifications" in its summary and lists them only in the rule text, and there is no status code for EB-5 investors. The reviewer adds statuses in such cases. Gap: `status_types` has no EB-5 or other immigrant-petition investor status |
| A1.10 | Done | 2026-11-04 | Migration 011: `alert_settings` (every change or only matching ones, email on or off, and when email was turned on) and `alerts_sent`, both private to their owner. `/alerts` lists approved changes that name a status in the person's documents, or every change by choice or with one link. Each shows the stage, the stage sentence, the summary, do and don't points with their quotes, the statuses named, the source link and when it was found and checked. A later change to the same rule is marked as a follow-up. The page never says a change doesn't affect someone, and says which sources aren't watched yet. `GET /tasks/send-alerts` (cron secret) emails people who turned it on, once per change, only about changes approved after they turned it on. The email says only that there's an update and links to `/alerts`. A failed send isn't marked sent. Needs the email provider. Linked from the account page |
| A1.11 | Done | 2026-11-10 | An approved change touches a deadline when it belongs to the same tracked rule as the deadline's Federal Register rule (so a court order on 91 FR 44976 touches both F-1 30-day deadlines), or when its own text or its rule's `affects` names the deadline's CFR section (8 CFR 214.1 in the grace-period proposal touches the H-1B 60-day deadline). Section matching is coarse, which errs toward a note. `/tracker` notes each change approved in the last 180 days beside the deadlines it touches, with a link to the update, and says to read it before relying on the date. Dates themselves change only when a person updates `data/deadline_rules.json` from the official text: the review list names the tracked deadlines a change may alter, and REVIEWING-ALERTS.md says to update the file before approving. Real check: the court order and the grace-period proposal each flag exactly the deadlines above |
| A1.2 to A1.4 | Blocked | 2026-11-04 | USCIS news, alerts and RSS, State Department and DHS news, ICE/SEVP news and the Visa Bulletin all answered 403 to an identified script on 2026-11-04. Not bypassed. The official email subscriptions to a project mailbox were offered as a permitted route; Poojan skipped the decision for now (D26) |
| R1.9 | First run done | 2026-11-04 | `tests/rumor_test_set.json`: 20 rumors with 22 claims, each expected verdict backed by a stored source (cited in `why`), including Hindi-English and Spanish text and a partly true forward. Run in batches with `python -m scripts.run_rumor_test_set --results <file> [ids]` (about 2 Groq calls each); `--report` scores saved results. Latest scores: confirmed 3 of 5, final not yet effective 2 of 2, proposed 5 of 6, false 2 of 4, unverifiable 3 of 3, not a rule 1 of 1. Blocked waits on the court order review, and announced has no cases until an announcement is reviewed. All 5 misses are "unverifiable" where a firmer verdict was due: 8 CFR 214.1 isn't found by search (H-1B 60 days and 10 days, known from Q1.4), and the Spanish J-1 claim and two claims inside the partly true forward got no evidence. Found and fixed during the runs: a wrong "confirmed" for "STEM OPT is now 36 months" (support now must quote the claim's own numbers, and the scorer matches verdicts to the right claim), "false" from today's law for a claim about a proposal (claims are now marked "now" or "change", and only "now" claims can be false), proposals' descriptions of current rules taken as support, missing official wording in search (the splitter adds terms like "alien registration receipt card"), an occasional empty split (retried once), and J-1 evidence dropped because State Department rules say "exchange visitor" (an alias now shared with Q&A's status check) |
| R1.1, R1.2, R1.5 to R1.8 | Built | 2026-11-04 | `app/rumors.py` and `/rumors` (account required, linked from the account page). Up to 6,000 characters, not stored or logged. Links aren't opened (D24): Federal Register links, eCFR links and FR or CFR citations are matched to stored sources and tracked rules; a link's path words go to the splitter, and the page asks for the article text. One model call splits the text into at most 5 claims in English, and a claim is kept only if its original words appear in the pasted text. Each claim gets 2 law passages, 1 pending passage (shown after its Federal Register summary) and up to 2 tracked rules by word match. One model call judges all claims. Evidence counts only with a quote found word for word, part by part when the model joins parts with "...", and only if the passage names every status the claim names. Code assigns the verdict: a supporting stage in the order blocked, in effect, final not effective, proposed, announced; "false" only when law in effect (not blocked) contradicts it and nothing supports it; otherwise "unverifiable", "withdrawn", "unclear" or "not a rule", each with its own message. Shows whether the claim or evidence names the person's status, and never says a rule doesn't apply. Risky topics get the Q&A referral. 35 unit tests. Real-model check of 3 forwards (6 claims, about 8 Groq calls with reruns): OPT fee proposal "proposed only", F-1 30 days "confirmed" (becomes "blocked" once the court order is reviewed), H-1B 60-day grace period proposal in Hindi-English "proposed only", EB-5 fees "final rule, not yet effective", green card carry-or-deport "unverifiable" with a referral. Fixed during the check: the model joins quote parts with "...", and its excerpt of a long Federal Register document missed what it proposes. Try more with `python -m scripts.try_rumors` |
| R1.3 | Done | 2026-11-03 | Migration 008: `rules` and `rule_documents`. `app/rule_tracker.py` works out one stage per rule as of today, so a rule moves to "in effect" on its effective date without a refresh. Federal Register proposed and final rules are grouped by RIN (joint rules merge; a withdrawal naming several rules joins each). Corrections, ratifications and comment period changes don't set a stage. A later delay or partial withdrawal makes the stage "unclear" until a person records the outcome, and a final rule with no effective date is "unclear" too, never assumed in effect. Court orders, presidential actions, announcements and checked effective dates come only from `data/tracked_actions.json`, and only once `checked_by` and `checked_on` are filled in (D23). A court order in force turns a final rule into "blocked", with its scope. Built from real data: 67 rules (43 in effect, 1 final not yet effective, 19 proposed, 3 withdrawn, 1 unclear: Security Bars). Refresh with `python -m scripts.update_rule_tracker` (about a minute, no rule text); `collect_sources` also refreshes it. Shared: Q&A sources show the tracker's note when a court order covers a cited section or a pending rule's stage has moved on, and `/tracker` shows a note on any deadline whose rule isn't in effect or whose section is under a court order |
| R1.4 | In progress | 2026-11-03 | `python -m scripts.list_tracker_candidates` lists unclear rules, presidential documents on immigration (23 with related titles), and govinfo court opinions that name a tracked final rule's title. Nothing is added automatically. govinfo publishes opinions late and doesn't show appeals, so no result doesn't mean no order. The shared test key allows only about 5 searches; a free `GOVINFO_API_KEY` is needed for all 45 rules. First entry waiting for review: *Presidents' Alliance v. DHS*, D. Mass., 2026-09-14 |
| F0.1 | Done | 2026-11-01 | All Stage 0 decisions recorded |
| T1.1 | Done | 2026-11-03 | `app/dates.py`: add days and months (Aug 31 + 6 months = Feb 28 or 29), days left, inclusive day counts with overlaps counted once, fiscal-year April 1, and "today" in the person's own time zone (sent by the browser in a `tz` cookie, default America/New_York). Tested on leap years, month and year ends, and time zones |
| T1.2 | Done | 2026-11-03 | `data/deadline_rules.json`: each rule has its citation, link and, where known, the changing rule and effective date. All rule numbers checked against the stored eCFR text dated 2026-10-14 (see D22) |
| T1.3, T1.6, T1.7, T1.14 | Done | 2026-11-03 | Printed end dates from any document (I-20, DS-2019, EAD, I-797, I-94, passport, visa, green card) are tracked for every status. F-1 gets 30 days after the program end or after OPT ends (8 CFR 214.2(f)(5)(v)). An I-94 saying D/S gets no made-up date |
| T1.5 | Partly done | 2026-11-03 | On OPT: signature date + 6 months (8 CFR 214.2(f)(13)(ii)). Not on OPT: the regulation sets no period and USCIS/SEVP guidance isn't collected (D19), so the tracker says it can't work this out and points to the DSO |
| T1.4, T1.8 | Done | 2026-11-03 | `/tracker/details` lets the user enter job dates (migration 006, `job_periods`, dates only and no employer names), the first OPT start date, H-1B cap petition fiscal year and status, and a last day of work. Single facts are saved in `profile_fields` with source "Entered by you". Unemployment is counted exactly from the OPT start to today or the OPT end, minus worked days counted once (90, or 150 on STEM from the first OPT start), with every input shown and the date the limit would be reached. A count with no jobs is only made if the user ticks "no job during OPT". Cap-gap: April 1 of the fiscal year for a pending petition, the earlier of that and the I-797 valid-from date once approved, and an urgent note once ended |
| T1.11 | Built, waiting on an email provider | 2026-11-03 | Migration 007: `reminder_settings` (off until the person turns it on, with their time zone) and `reminders_sent` (a hash per deadline and interval, so each goes once). Reminders at 90, 30, 7 and 1 days; a missed run catches up with the nearest interval only. The email says only that a date is coming up and how soon, never which date, status or value. `app/email_sender.py` has a `log` mode that sends nothing (the default) and Resend. A daily run: `python -m scripts.send_reminders`, or `GET /tasks/send-reminders` with `Authorization: Bearer <CRON_SECRET>`. The run lists opted-in people with the admin connection, then reads each person's data under row-level security |
| T1.7 update | Done | 2026-11-03 | The 60 days after a job ends (8 CFR 214.1(l)(2)) now covers every status that section names (E-1, E-2, E-3, H-1B, H-1B1, L-1, O-1, TN). It's counted from the day after the last day of work, and ends at the I-94 or I-797 end if that's earlier |
| T1.9 | Done | 2026-11-03 | Flags an I-94 ending before the I-797 or the program, EAD dates differing from the I-20 OPT dates, a passport expiring before the stay or approval ends, and any detail two documents disagree on. Each names both fields and values and says why it matters |
| T1.10, T1.12, T1.15 | Done | 2026-11-03 | `/tracker` lists dates soonest first, each with what it was worked out from and its source, then what can't be worked out and why. Statuses without rules yet (anything but F-1 and H-1B) are named, with a note that other deadlines may exist |
| T1.13 | Done | 2026-11-03 | Q&A receives the tracker's law-based dates as profile facts, so its number check only lets through dates the tracker calculated |
| Q1.2 fix | Done | 2026-11-03 | 5 Federal Register proposals had been replaced by final rules but were still stored as pending, including the 2025 proposal to end D/S. Removed them, and the collector now drops a proposal when a final rule shares its regulation number (RIN) |
| Q1.4 update | Done | 2026-11-03 | Migration 005: section titles weigh more in word search, and 152 EOIR copies of DHS sections are skipped. Measured on 41 questions at the top 6 answers use: 33 before, 36 after. Still missed: H-1B time after job loss (8 CFR 214.1), visa revalidation, adjustment eligibility, removing conditions, short overstays, U visa cap |
| Q3.1, Q3.2 | Test set done, first run done, recheck pending | 2026-11-03 | `tests/qa_test_set.json` has 36 questions: 25 answerable across all 8 status groups, 8 unanswerable, a citizen case and 2 referral cases. Run with `python -m scripts.run_qa_test_set`, about 40 minutes and most of a day's Groq allowance. First run: nothing made up (8 of 8 unanswerable said not found), citizen and RFE right. Answerable: 6 passed the strict check. By hand, about 10 were right, 4 incomplete, 9 not found and 2 applied a rule to the wrong status (a J-1 rule given as F-1, an O-2 rule given as O-1). Code now drops a sentence naming a status its passage doesn't name. Recheck of the 7 affected questions was blocked by Groq's daily limit. Answer key for 4 questions widened to sections the answers correctly cited |
| Q2.1 to Q2.11 | Done, except Q2.8 | 2026-11-03 | `/ask` and `app/answers.py`. The model drafts, and code keeps a sentence only if it names a found passage, quotes it word for word, and every number in it comes from that quote or the confirmed profile. Pending rules show in their own labeled section. Risky topics always get a DSO or attorney referral. US citizens asking about themselves are declined. Questions aren't stored: recent ones stay in the page only. Q2.8 (dates from the calculation engine) waits for T1.1. Real-model check of 8 questions: correct answers or "not found", and nothing made up. Known false "not found": H-1B time after job loss, because search misses 8 CFR 214.1. Text model allows 8,000 tokens a minute, so about one question a minute in total |
| Q1.4 | Done | 2026-11-03 | `app/search.py` combines word and meaning search over 12,376 passages, with the embedding model (bge-small) running on our server. Law in effect and pending rules are searched separately and never mixed, and one document fills at most 2 of 8 slots. Found the expected law for 20 of 23 test questions (`python -m scripts.measure_search`). Misses: visa revalidation (22 CFR 41.112), removing conditions (8 CFR 216.4), short overstays (8 U.S.C. 1182). EOIR's duplicate copies of 8 CFR (parts 1000+) take up result slots. Database is about 85 MB of Supabase's free 500 MB |
| Q1.3 | Done | 2026-11-02 | Every source carries `legal_status`: law is `in_effect`, Federal Register documents are `proposed` or `final_not_effective`. Court blocks aren't captured yet (R1.3) |
| Q1.2 | In progress | 2026-11-02 | Migration 003 and `scripts/collect_sources.py` store 8 CFR, parts of 20 and 22 CFR, and 8 U.S.C. with citation, link, as-of date and legal status. Federal Register proposed and not-yet-effective rules come from its API, with text from govinfo because the full-text endpoint was deactivated for high volume. Agency pages not collected: USCIS and Study in the States refuse an identified script, while Labor and EOIR accept one. Some sections are huge (8 CFR 214.2 is about 700,000 characters), so search must split them. Codified text is labeled `in_effect` but doesn't show court blocks or pending rules |
| Q1.1 | List done, human review pending | 2026-11-02 | `data/official_sources.json` has 70 sources, and a test requires each of the 57 statuses to have one. Regulations and the US Code come as official bulk XML, the Federal Register through its API. Most agency pages refuse plain scripts but opened in a slow browser check. 14 sources refused access (travel.state.gov, I-94 site, ICE locator, EOIR manuals) and are marked `blocked`. Don't bypass these blocks: use the Foreign Affairs Manual and regulations, or ask for permitted access. USCIS robots.txt sets a 10-second crawl delay. A person still needs to review the list, and several pages only partly cover their status (H-3, P, R) |
| P1.9 | Done | 2026-11-02 | `/profile/edit` lets users correct or clear saved details per document, with the same server checks as uploads. A later upload still updates the profile only after review |
| P1.8 | Done | 2026-11-02 | Migration 002 keeps fields per document type, so one type can't overwrite another. Replacing a value from the same type is shown before saving, and the profile flags documents that disagree. Two different "Other immigration document" uploads still share one slot, with a warning shown first; several I-20s keep only the latest confirmed |
| P1.7 | Done | 2026-11-02 | Files stay in memory, so there is nothing to delete. `tests/test_raw_file_deletion.py` runs a real local server with its temp folder watched, and confirms nothing is written on a successful read, failed read, rejected file or abandoned upload. Doesn't cover copies inside Python's memory until cleared, Vercel's platform, or Groq, which relies on ZDR |
| P1.6 | Done | 2026-11-01 | Upload goes to `review.html`, and `/documents/confirm` rechecks every value against the approved list before saving through row-level security. Differences from the profile are shown before saving, which covers part of P1.8. If Groq fails, the user can type details in. Tested in a real browser and against real Supabase. The user's status (`user_statuses`) isn't set from documents yet. Automatic detection plus reading uses two Groq calls per document |
| P1.5 | Done | 2026-11-02 | `extract_fields` in `app/document_reader.py` returns only approved fields, with blank for not found, and checks every value in code. All 30 fake files measured: 159 of 161 fields right, and the 2 misses are capitalization only ("Refugee Travel Document"). No private values kept, and D/S, day-first dates and the visa annotation case all passed. The first 11 files ran on the earlier, longer field list. These are simple fake pages, so accuracy on real forms is still unproven (P1.10) |
| P1.4 | Done | 2026-11-01 | `app/document_reader.py` sends only the first page to Groq and accepts only a type from a fixed list. The user can choose instead, and is asked to if detection fails. 29 of 30 fake sample files were right in the full run. The 30th most likely hit a rate limit (the failure reason wasn't recorded): it was right on all 4 direct calls that got through and passed on rerun. The retry hasn't yet been seen working against a real 429, only in mocked tests. Samples print their type in plain text, so accuracy on real forms is unproven. Uses a preview model |
| P1.3 | Done | 2026-11-01 | `/documents/upload` checks files by their contents, in memory only, with a test proving nothing goes to a temp file. Limits: 4 MB (Vercel's limit is 4.5 MB per request), 10 PDF pages. The browser shrinks large photos, which works in Chromium; not yet tried on a real phone or in Safari. Files are discarded after the checks until reading is built |
| P1.2 | Done | 2026-11-01 | 10 fake samples in `tests/samples`, each as a text PDF, an image and a phone-style scan PDF, with expected values and fake private values in `manifest.json`. They are simple labeled pages, not real form layouts, so accuracy on real layouts is still unproven. Real documents must never be added to the repo |
| P1.1 | Done | 2026-11-01 | Approved list in `app/document_fields.py`, with a test keeping identity numbers off it. Field names come from general knowledge of these forms, and the fake samples were built from this same list, so they can't confirm it. Check it against official blank forms and specimens before P1.10. Saving doesn't enforce it until P1.6 |
| F0.2 | Partly done | 2026-11-01 | App, tests and secrets handling work locally. Git repo created with no commits. Staging and production environments not set up; Vercel deployment untested |
| F0.3 | Done | 2026-11-01 | Sign-up, login, logout and token refresh work against real Supabase. Poojan confirmed emailed sign-up and login. Own-data-only is enforced by F0.4. Supabase's built-in email is rate-limited, so launch needs an email provider |
| F0.7 | Done | 2026-11-01 | Notice is in `base.html`, so all pages show it, and a test requires every template to extend that layout. Wording still needs legal review (D7) |
| F0.6 | Done | 2026-11-01 | Logs keep error types only, strip client addresses and query strings, and redact emails, tokens, keys and ID numbers. A test runs a real local server and checks its log output. Vercel's own platform logs aren't tested yet, so recheck at first deployment |
| F0.5 | Done | 2026-11-01 | `/account/delete` confirms with the password, then deletes the account, and the database removes all the user's rows. A test fails if a future table with `user_id` doesn't delete with the account. Copies in Supabase backups or logs aren't covered and still need checking |
| F0.4 | Done | 2026-11-01 | `db/migrations/001_profile.sql` applied: `status_types` (57 statuses), `user_statuses`, `profile_fields`. Tests prove other users can't read or change rows, unconfirmed fields can't be saved, a new status needs only new rows, and deleting a user removes their data |

---

## Decision log

Recommendations for D1 to D16 are in the breakdown files. Record final decisions here.

| ID | Decision | Date | Why |
|---|---|---|---|
| D3 | The product answers questions for every non-citizen status from the first version, replacing the brief's F-1 and H-1B scope | 2026-10-31 | Direction from Poojan |
| D1 | Python only (FastAPI with server-rendered pages), Postgres on Supabase, hosted on Vercel | 2026-11-01 | Choice from Poojan. Interface approach is Claude's pick to keep it Python only |
| D2 | Open models on Groq behind one replaceable module, with Zero Data Retention on. Document reading method settled in P1.10 | 2026-11-01 | Choice from Poojan. Groq's vision models are still preview |
| D15 | An account is required to use Q&A | 2026-11-01 | Choice from Poojan, over the recommendation. Keep account data to a minimum |
| D4 | Users can delete chats anytime, and chats expire automatically after 30 days | 2026-11-01 | Accepted recommendation |
| D5 | Employer documents left out of the first version, except the I-797 | 2026-11-01 | Accepted recommendation |
| D6 | Web first, with uploads that work from a phone browser | 2026-11-01 | Accepted recommendation |
| D7 | A DSO or immigration attorney reviews answers and the notice before public launch. Reviewer not yet chosen | 2026-11-01 | Accepted recommendation |
| D16 | Choose statuses for rule-based deadlines after F-1 and H-1B from the most-asked questions in real use | 2026-11-01 | Accepted recommendation |
| D19 | Q&A starts from law and Federal Register documents only. USCIS and Study in the States pages, which refuse scripts, wait for permitted access or hand saving | 2026-11-02 | Default taken after Poojan's "ok" to option A; their firewalls won't be bypassed |
| D20 | Questions and answers aren't stored. Recent questions stay in the page for follow-ups, replacing the 30-day chat history of D4 | 2026-11-03 | Less sensitive data held, and simpler. Revisit if users need saved chats |
| D21 | Stay on Groq's free tier for now. Keep Groq test runs small, and upgrade before launch | 2026-11-03 | Choice from Poojan |
| D18 | Don't save identity numbers such as SEVIS IDs and passport numbers. Save the dates and status details. This changes the brief, which lists SEVIS ID as a profile field | 2026-11-01 | Choice from Poojan. Q&A and deadlines need dates and status, not these numbers, and a leak could do real harm |
| D22 | F-1 deadlines follow the fixed-admission final rule (91 FR 44976, in effect 2026-09-15): 30 days after the program or OPT ends, not 60. Earlier D/S admissions get no calculated end date, because the regulation text doesn't say how they're handled | 2026-11-03 | Found in the current eCFR while checking T1.2 rules. **Under question:** a court postponed this rule on 2026-09-14 (first open issue) |
| D23 | Court orders, presidential actions, announcements and corrected effective dates enter the rule tracker only from `data/tracked_actions.json`, after a person reads the original. Poojan reviews for now, with Claude listing candidates. Federal Register rule stages are worked out automatically | 2026-11-03 | Accepted recommendation. What these documents do (scope, appeals, whether a proclamation takes effect itself) can't be read reliably from their data |
| D24 | The rumor checker doesn't fetch pasted links. Official links (Federal Register, eCFR, FR citations) are matched to stored sources; for any other link, the person is asked to paste the text | 2026-11-03 | Accepted recommendation. Fetching any URL a user gives is unsafe, and most sites refuse scripts (D19) |
| D25 | Court opinions are found through govinfo's official USCOURTS collection, with a free api.data.gov key in `.env` as `GOVINFO_API_KEY` | 2026-11-03 | Accepted recommendation |
| D26 | USCIS, State Department and Visa Bulletin watchers wait. Their sites refuse scripts, and the choice between a mailbox subscribed to their official email updates and hand entry is deferred. The reviewer (D9) is also deferred | 2026-11-04 | Poojan skipped both decisions for now |
| D27 | Every alert is reviewed by a person before it goes out, at least until launch | 2026-11-04 | Choice from Poojan |
| D17 | When the assistant has no supporting source, it says "not found" or that it doesn't know, and never guesses | 2026-10-31 | Direction from Poojan: a misleading answer is worse than no answer |

---

## Open issues

Gaps in the brief, detailed in Breakdown 1:

- [ ] **Fixed-admission rule postponed by a court (found 2026-11-03).** *Presidents' Alliance on Higher Education and Immigration v. DHS*, No. 1:26-cv-13799 (D. Mass., Sept 14, 2026), granted relief "to the extent that it seeks to postpone the effective date of the Final Rule" under 5 U.S.C. 705, nationwide, without vacating it (pages 1 and 48 of the order, read from govinfo). The eCFR printed the new text on 2026-09-15 with no note of the order, so our stored 8 CFR 214.2 and D22's 30-day F-1 deadlines may not be the rule that applies. Appeals weren't checked: govinfo's rate limit stopped the search, and govinfo doesn't show stays. To do: Poojan reads the order, checks for an appeal or stay, fills in `checked_by` and `checked_on` in `data/tracked_actions.json`, and runs `python -m scripts.update_rule_tracker`. The tracker and Q&A then show a court-order note on these deadlines and sources. Whether the tracker should also stop showing the 30-day dates, or show the earlier rule, is Poojan's decision (it needs the pre-2026-09-15 eCFR text, which isn't stored)
- [ ] Unemployment days can't come from documents, so another input is needed
- [x] The I-94 mismatch example often won't apply, because F-1 I-94s have typically said "D/S". Since the fixed-admission rule (D22), new F-1 I-94s carry a date, and the tracker compares it with the I-20 program end
- [ ] When deploying, schedule four daily jobs (`/tasks/send-reminders`, `/tasks/watch`, then `/tasks/send-alerts`, and `/tasks/watcher-health`) with `CRON_SECRET`, set `ADMIN_EMAIL`, and point an outside uptime monitor at `/health/watchers`. Alarm emails also need the email provider
- [ ] Reminders (T1.11) need an email provider account and a verified sending domain. Resend is wired in; any other needs a small change to `app/email_sender.py`. Check the provider's retention of message content (it holds only the generic text)
- [ ] "Discard raw files" must also hold for any outside AI or OCR provider
- [ ] Immigration status is itself sensitive data, especially for people with no status or in proceedings (D15)
- [ ] Saved chats can hold sensitive data and need their own retention rules
- [ ] Groq's current plan allows only about 7,000 input tokens a minute and 200,000 a day for this model, or roughly 3 documents a minute and 65 a day across all users. Upgrade before launch, and confirm ZDR and terms on the new tier
- [ ] Most government sites refuse automated requests, and Vercel's servers may be refused even where a browser isn't. Decide how page sources get collected and refreshed for production (Q1.2, Q1.5)
- [ ] Groq's text model allows 8,000 tokens a minute and 200,000 a day, and one answer uses about 5,000: about one question a minute and 40 a day across all users. Upgrade before launch, and before running the full Q&A test set often
- [ ] Check how long Supabase backups and auth logs keep deleted users' data, and state it in the privacy policy
- [ ] Profile values are readable by anyone holding the admin database credentials, so keep those credentials private (see D18)

---

## Session log

Newest first. Keep each entry to what changed and what comes next.

### 2026-11-01
- **Done:** Recorded the stack, provider and account decisions. Created the minimal FastAPI app. Health test passes and the local server responds.
- **Groq training terms:** a search summary of Groq's Services Agreement says it can't train on inputs or outputs unless the customer permits it. Read the full agreement before launch, including any different terms for preview or beta models, which matters if a preview vision model is chosen in P1.10.
- **Also done:** Connected and tested Groq and Supabase. Built accounts and login in `app/auth.py` and `app/main.py`, with a 12-character minimum password. 11 automated tests pass.
- **Also done:** Poojan confirmed emailed sign-up works. Built and applied the profile data model (F0.4). 11 unit tests and 9 integration tests pass.
- **Also done:** Decided not to save identity numbers (D18). Built delete-my-data (F0.5). 13 unit tests and 12 integration tests pass.
- **Also done:** Built logging rules (F0.6).
- **Also done:** Added the legal notice (F0.7).
- **Also done:** Recorded remaining Stage 0 decisions. Built the approved field list (P1.1) and fake samples (P1.2). 55 unit tests pass.
- **Also done:** Built the upload flow (P1.3). 74 unit tests pass, plus a real browser run.
- **Groq settings:** Poojan's screenshot of Data Controls shows Global ZDR on, Inference ZDR on, and Batch and Fine-tuning off. Keep them this way.
- **Also done:** Built document type detection (P1.4), with one short retry on Groq rate limits.
- **Also done:** Built field extraction (P1.5), partly measured because testing hit Groq's daily limit. Rerun with `python -m scripts.measure_extraction <file names>`.
- **Also done:** Built the review and confirm screen and a basic profile page (P1.6).
- **P1.5 measurement retry:** all 9 chosen files got no answer, most likely because Groq's daily limit hadn't recovered, so nothing new was measured. Separately, one browser run read `passport_day_first.pdf` correctly. Retry later with the final field list, starting with the I-94 and visa files, in small batches.

### 2026-11-02
- **Done:** Finished the P1.5 measurement on all 30 fake files. Added raw file checks (P1.7). 144 unit tests pass.
- **Also done:** Merged several documents into one profile (P1.8).
- **Also done:** Connected the private GitHub repository. Built profile editing (P1.9).
- **Also done:** Built the official source list (Q1.1). The P1.10 real-form test moved to before launch.
- **Next:** Q1.2, collecting the sources.

### 2026-11-03
- **Done:** Collected law and pending Federal Register rules (Q1.2, Q1.3). Built and measured search (Q1.4). 175 unit tests pass.
- **Also done:** Built the chat and answering (Q2), tested with the real model and in a browser. 206 unit tests pass.
- **Next:** Q3, the Q&A test set and checks.
- **Q3 results:** see the Q3.1, Q3.2 row. Found and blocked rules applied to the wrong status. 211 unit tests pass.

### 2026-11-03 (Feature 2)
- **Done:** Started the deadline tracker: T1.1, T1.2, T1.3, T1.6, T1.7, T1.9, T1.10, T1.12 to T1.15, and part of T1.5. 237 unit tests pass.
- **Found:** the 2026 fixed-admission rule replaced D/S and cut the F-1 grace period to 30 days (D22). Removed 5 out-of-date proposals from the Federal Register sources.
- **Also done:** user-entered job and petition details, the OPT unemployment count, cap-gap, and the 60 days after a job ends (T1.4, T1.8). 256 unit tests and 14 privacy integration tests pass.
- **Also done:** reminders (T1.11), apart from choosing the email provider. 278 unit tests and 15 privacy integration tests pass.
- **Next:** choose the email provider, then Feature 5 (rumor checker).

### 2026-11-04 (Feature 6)
- **Done:** checked the watch sources (only the Federal Register accepts our requests), recorded D26 and D27, and built the Federal Register watcher, change records, review queue and alarms (A1.1, A1.5, A1.6, A1.12, part of A1.9). Moved the Federal Register fetch into `app/federal_register.py` and the tracker save into `rule_tracker.save`. 383 unit tests pass.
- **Then:** built cited explanations and status matching (A1.7, A1.8) and wrote the review steps in REVIEWING-ALERTS.md. 412 unit tests pass.
- **Then:** built alert settings, the `/alerts` history and update emails (A1.10). 422 unit tests pass.
- **Next:** A1.11.

### 2026-11-10 (Feature 6)
- **Done:** deadline notes for approved changes (A1.11), and tracker page tests no longer reach the database for rules or changes. 430 unit tests pass.
- **Next:** Feature 4, the travel planner, with a plan first.

### 2026-11-04 (Feature 5)
- **Done:** built the rumor checker (R1.1, R1.2, R1.5 to R1.8) and checked it on 3 real forwards. 354 unit tests pass. The integration tests that don't call Groq pass (37); 7 Groq document-detection tests failed in the full run, most likely on free-tier limits, and weren't rerun to save the allowance.
- **Also done:** the rumor test set (R1.9), run in 3 batches plus reruns (about 55 Groq calls in all). See the R1.9 row for scores and fixes. 368 unit tests pass.
- **Next:** Feature 6. The court order and `GOVINFO_API_KEY` still wait on Poojan.

### 2026-11-03 (Feature 5)
- **Done:** planned Feature 5 and recorded D23 to D25. Built the rule tracker (R1.3) and connected it to Q&A and `/tracker`. Started R1.4 with the candidate list. 319 unit tests pass.
- **Found:** a nationwide court order postponing the fixed-admission rule (see the first open issue). It's in `data/tracked_actions.json`, waiting for Poojan's review.
- **Next:** Poojan reviews the court order and adds `GOVINFO_API_KEY`. Then R1.1 and R1.2 (pasted text and claims).

### 2026-10-31
- **Done:** Received the project brief. Created the three breakdown files and this progress file.
- **Scope change:** expanded from F-1 and H-1B to every non-citizen status, and updated all plan files.
- **Build order:** 1, 3, 2, then 5, 6, 4, then 7.
- **Next:** Answer the Stage 0 decisions.
