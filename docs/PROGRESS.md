# Visa Assistant: Progress

**Starting a new chat?** Read this file first, then the breakdown file for the current stage.

**Keep this file current:** update it whenever a task's status changes, a decision is made, or a work session ends.

---

## Current state

- **Last updated:** 2026-11-01
- **Current stage:** Stage 0, Foundation. The app runs locally with sign-up, login and logout, and the profile tables are live in Supabase with row-level security. Work is on `main` in the private GitHub repository `Poojan3108/immigra-ai`, and nothing is deployed.
- **Next step:** Plan the real-form accuracy test (P1.10), then the official source library (Q1.1). Vercel setup (rest of F0.2) can follow when a deployed version is needed.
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
| [BREAKDOWN-2-features-5-6-4.md](BREAKDOWN-2-features-5-6-4.md) | Features 5, 6, 4 | Not started |
| [BREAKDOWN-3-feature-7.md](BREAKDOWN-3-feature-7.md) | Feature 7 | Not started |

---

## Stage tracker

| Stage | Work | Task IDs | Status |
|---|---|---|---|
| 0 | Foundation | F0.x | In progress |
| 1 | Feature 1: Profile from documents | P1.x | Not started |
| 2 | Feature 3: Personalized Q&A | Q1.x to Q3.x | Not started |
| 3 | Feature 2: Deadline and risk tracker | T1.x | Not started |
| 4 | Feature 5: Rumor checker | R1.x | Not started |
| 5 | Feature 6: Update alerts | A1.x | Not started |
| 6 | Feature 4: Travel planner | V1.x | Not started |
| 7 | Feature 7: Community experiences | C1.x to C3.x | Not started |

---

## Tasks finished or in progress

Add a row when a task starts. Tasks not listed here haven't started.

| Task ID | Status | Date | Notes |
|---|---|---|---|
| F0.1 | Done | 2026-11-01 | All Stage 0 decisions recorded |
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
| D18 | Don't save identity numbers such as SEVIS IDs and passport numbers. Save the dates and status details. This changes the brief, which lists SEVIS ID as a profile field | 2026-11-01 | Choice from Poojan. Q&A and deadlines need dates and status, not these numbers, and a leak could do real harm |
| D17 | When the assistant has no supporting source, it says "not found" or that it doesn't know, and never guesses | 2026-10-31 | Direction from Poojan: a misleading answer is worse than no answer |

---

## Open issues

Gaps in the brief, detailed in Breakdown 1:

- [ ] Unemployment days can't come from documents, so another input is needed
- [ ] The I-94 mismatch example often won't apply, because F-1 I-94s have typically said "D/S"
- [ ] "Discard raw files" must also hold for any outside AI or OCR provider
- [ ] Immigration status is itself sensitive data, especially for people with no status or in proceedings (D15)
- [ ] Saved chats can hold sensitive data and need their own retention rules
- [ ] Groq's current plan allows only about 7,000 input tokens a minute and 200,000 a day for this model, or roughly 3 documents a minute and 65 a day across all users. Upgrade before launch, and confirm ZDR and terms on the new tier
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
- **Next:** P1.10, the real-form accuracy test.

### 2026-10-31
- **Done:** Received the project brief. Created the three breakdown files and this progress file.
- **Scope change:** expanded from F-1 and H-1B to every non-citizen status, and updated all plan files.
- **Build order:** 1, 3, 2, then 5, 6, 4, then 7.
- **Next:** Answer the Stage 0 decisions.
