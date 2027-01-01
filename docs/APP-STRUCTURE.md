# Visa Assistant: how the app is put together

This file explains the whole app: what each screen does, which feature it belongs to, what code and data sit behind it, and what runs in the background. It describes the app as built on 2026-12-28. For what's done and what's next, see [PROGRESS.md](PROGRESS.md). For why things were built this way, see the three breakdown files.

---

## 1. The app in one paragraph

Visa Assistant helps people in the US on a visa or other non-citizen status understand their own situation. A person uploads their immigration documents. The app reads the key dates and details and shows them back for the person to confirm. Those confirmed details become their **profile**. Every feature then uses that profile together with a **library of official law** (regulations, the US Code and the Federal Register) to answer questions, work out deadlines, check rumors, plan trips and explain new rules. Every answer cites an official source or says "not found".

### Five rules every screen follows

1. **Cite or say "not found".** No answer without an official source.
2. **Information, not legal advice.** Risky situations (status violations, RFEs, denials, removal, overstays) get a referral to a DSO or immigration attorney.
3. **Exact dates, never estimates.** Dates are worked out in code. The AI never calculates a date.
4. **Official, pending and anecdotal stay separate.** Rules in effect, proposed rules, court-blocked rules and rumors are always labeled differently.
5. **Privacy first.** Uploaded files are never saved. Only the confirmed fields are stored, and a person can delete one document or their whole account.

---

## 2. How it's built

| Part | What we use | Notes |
|---|---|---|
| Web server | Python, FastAPI | One app in `app/main.py`. Pages are built on the server (no separate frontend app) |
| Pages | Jinja templates in `app/templates/` | Plain HTML forms, so they work on a phone browser |
| Database and login | Supabase (Postgres and Supabase Auth) | Row-level security: a signed-in person can only ever read or change their own rows |
| AI | Groq, through `app/ai.py` only | Text model `openai/gpt-oss-120b` and vision model `qwen/qwen3.8-27b`. Swapping provider means changing one file |
| Search | `fastembed` with `BAAI/bge-small-en-v1.5`, on our own server | Questions are never sent to an outside search service |
| Email | `app/email_sender.py` | Resend is wired in; turned on once a provider and sending domain are chosen |
| Hosting | Runs locally today | Planned: Vercel, with a daily scheduler calling the `/tasks/...` endpoints |

### What happens on a typical request

```
Browser ──► FastAPI route (app/main.py)
              │  checks the login cookie (app/auth.py)
              ▼
        feature module (profile, deadlines, answers, rumors, travel, alerts ...)
              │  the person's rows, via user_transaction() ──► Supabase (row-level security)
              │  the shared law library and rule tracker   ──► Supabase
              │  the AI, only where the feature needs it   ──► app/ai.py ──► Groq
              ▼
        Jinja template (app/templates/*.html) ──► HTML back to the browser
```

`user_transaction(user_id)` in `app/db.py` is the only way user data is read or written. It runs each query as that user, so the database itself refuses anything that isn't theirs.

---

## 3. Screens

All screens except sign-up and log-in need a signed-in person. Logged-out visitors are sent to `/login`. Every page ends with the same footer: general information, not legal advice; talk to a DSO or attorney for risky situations.

### 3.1 Getting in and out

| Screen | URL | What the person sees and can do |
|---|---|---|
| Create an account | `/signup` | Email and password. Supabase sends a confirmation email |
| Check your email | (after sign-up) | Asks them to confirm their email, then log in |
| Log in | `/login` | Email and password. On success goes to the account page |
| Log out | `POST /logout` | Clears the login cookie, back to `/login` |
| Delete your account | `/account/delete` | Explains what will be deleted, with "Delete my account and data" and "Keep my account" |
| Account deleted | (after deleting) | Confirms everything is gone, with a link to create a new account |

Deleting the account removes the login and, through the database, every row that belongs to the person: profile, jobs, reminders, alert settings and saved trips.

### 3.2 Home: Your account (`/account`, `/` redirects here)

The hub. Links to every feature:

- Ask a question → `/ask`
- Check a rumor → `/rumors`
- See your deadlines → `/tracker`
- Plan a trip abroad → `/travel`
- Official updates → `/alerts`
- View your profile → `/profile`
- Upload a document → `/documents/upload`
- Log out, and Delete my account and data

### 3.3 Feature 1: Profile from documents

| Screen | URL | What it does |
|---|---|---|
| Upload a document | `/documents/upload` | Pick a PDF or photo. Checked in memory: real file type by its contents, at most 4 MB and 10 pages. Large phone photos are shrunk in the browser first. The file is never written to disk |
| Review your details | (after upload) | The AI works out the document type, then reads the allowed fields. Each one is shown in an editable box. Differences from what's already in the profile are pointed out. If the AI is unavailable, the person can type the details in. "Confirm and save" |
| Save | `POST /documents/confirm` | Every value is checked again against the allowed field list before saving. Anything not on the list is thrown away |
| Your profile | `/profile` | Every confirmed detail, grouped by the document it came from, plus details typed in by the person ("Entered by you"). Each group has "Edit … details" and "Remove this document" |
| Edit details | `/profile/edit?document_type=…` | The review screen again, filled in with saved values |
| Remove a document | `/profile/remove?document_type=…` | Confirmation page saying how many details will go. "Yes, remove" deletes every detail from that document type. Typed-in details and other documents stay |

**Documents it reads:** I-20, DS-2019, EAD card, I-797 approval notice, I-94, passport, visa stamp, green card.

**Code:** `app/uploads.py` (file checks), `app/document_reader.py` (what document is this, first page only), `app/document_fields.py` (the only fields that may be saved), `app/profile.py` (save, read, edit, remove).
**Tables:** `profile_fields`, `status_types`, `user_statuses`.
**AI:** yes, two calls per document (detect the type, then read the fields). The person always confirms before anything is saved.

### 3.4 Feature 3: Personalized Q&A (`/ask`)

The person types a question. The page shows:

- **The answer**, written only from official passages, with a numbered citation after each statement.
- **Sources**: each cited passage with its exact citation (for example 8 CFR 214.2(f)(10)) and a link to the official text.
- **Pending rules (not law yet)**: related proposed or court-blocked rules from the rule tracker, kept apart from the answer.
- A prompt to update the profile if the answer depends on details the profile lacks.
- "Not found" when the library has nothing that answers it. The app never fills the gap with a guess.

**How it works:** `app/search.py` finds the best passages from about 11,300 law passages by combining word search and meaning search. `app/answers.py` gives them, with the person's profile, to the AI to draft an answer. Code then removes any sentence whose citation doesn't match a real passage it was given.
**Tables:** `source_documents`, `source_passages` (the library), plus the person's profile.
**AI:** yes, one call per question.

### 3.5 Feature 2: Deadline and risk tracker

| Screen | URL | What it shows |
|---|---|---|
| Your deadlines | `/tracker` | **Your documents don't match**: conflicts between documents (for example the I-94 class differs from the visa). **Counts**: running numbers such as OPT unemployment days used out of 90 or 150. **Dates, soonest first**: each deadline with days left, the rule it comes from and its citation. **What we can't work out**: what's missing and why. **Email reminders**: turn on or off. Notes beside a date when an approved official update changes it |
| Details for your deadlines | `/tracker/details` | Facts documents don't show: job start and end dates during OPT (add and remove), cap-gap petition details, last work day. Saved as "Entered by you" |

**What it covers today:** printed end dates on every document, F-1 grace periods, OPT and STEM OPT unemployment days, cap-gap, H-1B job loss grace period, document mismatches. Rules live in `data/deadline_rules.json`, each with its citation.
**Code:** `app/deadlines.py` (no AI), `app/dates.py` (all date maths, in the person's own time zone), `app/reminders.py`.
**Tables:** `job_periods`, `reminder_settings`, `reminders_sent`.
**AI:** none.

### 3.6 Feature 5: Rumor checker (`/rumors`)

The person pastes a headline or a forwarded message. The page splits it into separate claims and, for each one, shows:

- **A verdict with a plain opening sentence**, for example "This is the rule now", "This has been proposed, not passed", "This isn't in effect" (blocked by a court), "This isn't the rule", or "Treat this as a rumor" (no official rule, proposal or announcement says this).
- **Evidence**: the exact quote and source that supports or contradicts the claim.
- **The rule today**: a quote from the law in effect right now on that subject. It is never taken from a proposal. If the current law can't be found, the page says so and suggests a DSO or attorney.
- A link to the profile when a claim only applies to some statuses.

**How it works:** the AI splits the text into claims, search finds law passages and tracked rules for each, and the AI says which evidence supports or contradicts each claim. **Code then decides the verdict**: it checks every quote word for word, checks the rule's stage in the rule tracker, and checks that numbers in the claim really appear in the evidence.
**Code:** `app/rumors.py`, using `app/search.py` and `app/rule_tracker.py`.
**AI:** yes, a few calls per check.

### 3.7 Feature 6: Official updates (`/alerts`)

- A list of **approved** changes to immigration rules from the Federal Register, newest first. Each shows the document title, **What changes**, **What to do** and **What not to do**, all cited.
- A switch between "Show only changes that name your status" and "Show every change".
- **Update settings**: whether to get update emails.

Nothing reaches this page until a person reviews it (see the review step in section 4).
**Code:** `app/watch.py` (finds changes), `app/alerts.py` (explains them and works out who they affect), `app/federal_register.py`.
**Tables:** `watcher_runs`, `rule_changes`, `alert_settings`, `alerts_sent`, plus `rules` and `rule_documents` (the rule tracker).
**AI:** yes, to write the explanation of each change, before review.

### 3.8 Feature 4: Travel planner (`/travel`)

**Form:** leave date, return date, destination country, return port (optional), and three questions that are never saved: a pending green card application (I-485), an approved advance parole document, and any removal proceedings, overstay or time out of status. "Check this trip" or "Check and save this trip".

**The plan:**

- **What we found**: each item marked **Needs attention**, **Check this** or **Looks fine**, with what it's based on and its citation. Checks include:
  - passport valid six months past return
  - a new visa stamp needed (expired, or for a different status)
  - automatic visa revalidation for short trips to Canada, Mexico and nearby islands, shown only as "may apply" with the conditions we can't check
  - F-1 travel signature age, the five-month absence rule and OPT re-entry
  - H-1B approval notice valid on return
  - green card holders: 180 days and one year away, and the reentry permit
  - pending I-485 without advance parole
- **Referral** instead of steps for asylum, refugee, TPS, DACA, parole, or anyone who ticks the risk question.
- **Deadlines that fall during your trip**, from the tracker.
- **Documents to carry**.
- **What we couldn't check**, plus a link to State Department visa wait times (D29).
- **Travel restrictions**: only presidential actions a person has checked, plus a link to travel.state.gov.
- **Your saved trips**: open one (its plan is worked out again from today's rules) or "Delete this saved trip".

**Code:** `app/travel.py` (no AI), rules in `data/travel_rules.json`, each with its citation.
**Tables:** `travel_plans` (dates, country and port only).
**AI:** none.

### 3.9 Feature 7: Community experiences (not built)

Planned: anecdotes from other visa holders, labeled and kept apart from official guidance. Waiting on decisions D12 to D14. See [BREAKDOWN-3-feature-7.md](BREAKDOWN-3-feature-7.md).

### Screen map

```
/signup ─► check email ─► /login
                            │
                            ▼
                        /account ──────────────────────────────────────────────┐
   ┌──────────┬──────────┬────────┴─┬──────────┬──────────┬─────────────┐       │
   ▼          ▼          ▼          ▼          ▼          ▼             ▼       ▼
/documents  /profile    /ask     /rumors   /tracker    /travel      /alerts  /account/delete
 /upload     │                              │            │
   │         ├─ /profile/edit               └─ /tracker/details
   ▼         └─ /profile/remove                (jobs, cap-gap, last work day)
 review ─► /documents/confirm ─► /profile
```

---

## 4. What runs without a person clicking

Each job is a URL that a daily scheduler calls with a shared secret (`CRON_SECRET`). Without the secret the URL answers "Not found". Each one can also be run by hand as a script.

| Job | URL | Script | What it does |
|---|---|---|---|
| Watch for rule changes | `/tasks/watch` | `scripts.watch_sources` | Reads the Federal Register, updates the rule tracker, stores each change for review, then has the AI explain up to 2 waiting changes |
| Check the watchers | `/tasks/watcher-health` | (same script) | Raises an alarm if a watcher failed or stopped running |
| Send update emails | `/tasks/send-alerts` | | Emails people about **approved** changes that affect them |
| Send reminders | `/tasks/send-reminders` | `scripts.send_reminders` | Emails people before their deadlines, if they turned reminders on |
| Health checks | `/health`, `/health/watchers` | | For an outside uptime monitor. Shows only watcher names and error types |

### The human review step

A rule change never reaches users automatically (D9). A reviewer runs `python -m scripts.review_changes` to read each change and its AI explanation, adds the statuses it affects, and approves or rejects it. Only approved changes appear on `/alerts`, in emails, and as notes on the tracker and travel pages. See [REVIEWING-ALERTS.md](REVIEWING-ALERTS.md).

### The rule tracker (shared by four features)

`app/rule_tracker.py` gives every tracked federal rule one **stage**: in effect, final but not yet in effect, proposed, blocked by a court, announced, withdrawn, or unclear. Q&A, the rumor checker, the tracker and the travel planner all read the same stages, so they never disagree. Stages come from Federal Register documents. Court orders and presidential actions are added only by hand in `data/tracked_actions.json`, and only count once a person fills in `checked_by` and `checked_on`.

---

## 5. The data

### Database tables (Supabase)

| Table | Holds | Belongs to |
|---|---|---|
| `status_types` | The 57 immigration statuses the app knows | Shared |
| `user_statuses` | A person's statuses | Person |
| `profile_fields` | Confirmed details, each tagged with the document type it came from | Person |
| `job_periods` | Job dates during OPT | Person |
| `reminder_settings`, `reminders_sent` | Reminder choice and what was sent | Person |
| `alert_settings`, `alerts_sent` | Update email choice and what was sent | Person |
| `travel_plans` | Saved trips: dates, country, port | Person |
| `source_documents` | The law library: one row per section or Federal Register document | Shared |
| `source_passages` | The library cut into searchable passages, with their embeddings | Shared |
| `rules`, `rule_documents` | The rule tracker | Shared |
| `watcher_runs`, `rule_changes` | Watcher history and changes waiting for review | Shared |

"Person" tables have row-level security: only the owner can read or change them, and they are deleted with the account. Migrations are in `db/migrations/` (001 to 012) and are applied with `python -m scripts.migrate`.

### Data files (`data/`)

| File | What it is |
|---|---|
| `official_sources.json` | The 70 official sources the library is built from, at least one per status. 14 are marked blocked because the site refuses scripts |
| `deadline_rules.json` | Deadline rules for the tracker, each with its citation |
| `travel_rules.json` | Travel rules for the planner, each with its citation, checked against eCFR and the US Code on 2026-12-28 |
| `tracked_actions.json` | Court orders and presidential actions, added by hand after a person reads them |

---

## 6. Code map

```
app/
  main.py              every route and page; login checks; the /tasks endpoints
  config.py            settings read from .env (keys stay there, never in code)
  db.py                database connections; user_transaction() for all user data
  auth.py              Supabase sign-up, log-in, account deletion
  logging_config.py    logs hold event names and error types only, never user values
  ai.py                the only file that talks to the AI provider
  email_sender.py      the only file that sends email
  dates.py             all date maths
  uploads.py           in-memory file checks                     (Feature 1)
  document_reader.py   detect and read documents with the AI     (Feature 1)
  document_fields.py   the allowed field list                    (Feature 1)
  profile.py           confirmed profile: save, edit, remove     (Feature 1)
  search.py            word plus meaning search over the library (Feature 3)
  answers.py           cited answers, unsupported text removed   (Feature 3)
  deadlines.py         deadlines, counts, mismatches             (Feature 2)
  reminders.py         reminder emails                           (Feature 2)
  rumors.py            claim-by-claim rumor checks               (Feature 5)
  rule_tracker.py      one stage per rule, shared                (Features 2 to 6)
  federal_register.py  Federal Register API client               (Feature 6)
  watch.py             change watcher and watcher health         (Feature 6)
  alerts.py            explanations, who's affected, emails      (Feature 6)
  travel.py            travel plans                              (Feature 4)
  source_library.py    turns official bulk files into citable sections
  templates/           one HTML file per screen; base.html is the shared layout

scripts/               run with: python -m scripts.<name>
  collect_sources      refresh the law library, then run the watcher
  build_search_index   cut new or changed documents into passages and embed them
  watch_sources        one watcher run plus a health check
  review_changes       the human review step for rule changes
  update_rule_tracker  rebuild only the rule tracker
  list_tracker_candidates  court opinions and presidential documents worth reading
  check_sources        confirm each official source still opens
  send_reminders       send today's reminders
  migrate              apply database migrations
  make_samples, make_upload_sets   fake documents for tests and hand testing
  measure_extraction, measure_search, run_qa_test_set, run_rumor_test_set   accuracy measurements
  try_answers, try_rumors, try_alerts   quick checks with the real AI

tests/                 pytest. Unit tests run by default; tests against the real
                       database are marked "integration" (python -m pytest -m integration)
  samples/             fake documents only; never real immigration documents
  samples/upload_sets/ 11 made-up people with matching documents, for trying the app by hand
  *_test_set.json, travel_scenarios.json   expected results the measurements check against

docs/                  PROGRESS.md (status), BREAKDOWN-1/2/3 (plans and decisions),
                       REVIEWING-ALERTS.md (reviewer guide), this file
```

---

## 7. Where the AI is and isn't used

| Feature | AI used for | Decided by code |
|---|---|---|
| Profile from documents | Recognizing the document type and reading its fields | Which fields may be saved; the person confirms every value |
| Q&A | Drafting the answer from given passages | Finding the passages; removing statements without a valid citation; "not found" |
| Rumor checker | Splitting claims; pointing to evidence | Checking quotes word for word; the rule's stage; numbers; the verdict |
| Update alerts | Writing the plain explanation of a change | Detecting the change; its stage; human approval before anyone sees it |
| Deadline tracker | Not used | Everything |
| Travel planner | Not used | Everything |

The AI runs on Groq's free tier, which has daily limits. When it's unavailable, features that need it say so instead of guessing, and uploads fall back to typing details in.

---

## 8. Running it locally

```
.venv/Scripts/python -m uvicorn app.main:app --port 8000 --reload
```

Then open http://127.0.0.1:8000. Keys (Supabase, Groq, govinfo) live in the local `.env` and must never go in the repo. For trying screens by hand, upload the fake documents in `tests/samples/upload_sets/`. Its `README.txt` says what each made-up person should see.
