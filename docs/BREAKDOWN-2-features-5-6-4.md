# Breakdown 2: Rumor Checker, Update Alerts, Travel Planner

Features 5, 6 and 4, built in that order, after Breakdown 1 is complete.

**Depends on:** the confirmed profile, the official source library, source status labels, the date calculation engine and the rules data from Breakdown 1.

**Rule for this file:** it holds the plan. Task status lives in [PROGRESS.md](PROGRESS.md), using the task IDs below.

**Why this order:** the rumor checker needs to know the current stage of each rule. Update alerts reuse that same tracking, and the travel planner then benefits from up-to-date rules.

---

## Stage 4: Feature 5, Rumor checker

**Goal:** the user pastes a headline or forward, and each claim in it gets a staged verdict with a source.

| ID | Task | Done when |
|---|---|---|
| R1.1 | Accept pasted text and links | Long, messy and non-English-mixed forwards are handled |
| R1.2 | Split the text into individual claims | Each claim is shown and judged separately |
| R1.3 | Build a rule tracker holding each rule's current stage, source and dates | One rule has one stage, shared across all features |
| R1.4 | Add court decisions to the sources | "Blocked by a court" can be backed by a citation |
| R1.5 | Match claims to rules and sources | The evidence for each verdict is shown |
| R1.6 | Assign one of the six verdicts | Each verdict follows written criteria (below) |
| R1.7 | Show how the rule affects this user's profile | The result says whether the claim touches their status |
| R1.8 | Build the results screen | Verdict, citation and "as of" date are shown for every claim |
| R1.9 | Build a test set of real and false rumors at every stage | Accuracy is reported per verdict |

### Verdicts

| Verdict | Criteria to confirm during R1.6 |
|---|---|
| Confirmed and in effect | Official text exists and its effective date has passed, with no court block |
| Final rule, not yet effective | Final rule is published and its effective date is in the future |
| Proposed only | Published as a proposed rule, with no final rule |
| Blocked by a court | An order currently stops all or part of the rule, with the scope stated |
| Announced, but no official text yet | An official announcement exists, without the implementing text |
| False or unverifiable | Official sources contradict it, or nothing can be found |

### How it's built (decided 2026-11-03, D23 to D25 in PROGRESS)

- **Rule tracker (R1.3):** `app/rule_tracker.py` works out each rule's stage from its documents. Federal Register rules come in automatically and are grouped by RIN. Court orders, presidential actions, announcements and checked effective dates come only from `data/tracked_actions.json`, after a person has read the original. If the documents don't settle a stage, it's "unclear" with the reason, never guessed.
- **Links (R1.1):** no fetching. Official links and Federal Register citations are matched to stored sources; for other links, the person is asked to paste the text.
- **Claims (R1.2):** one model call splits the text into at most 5 claims in English. Each claim keeps its original words, and code checks that they appear in the pasted text.
- **Verdicts (R1.5, R1.6):** the model only picks evidence and says whether it supports or contradicts the claim, with a word-for-word quote checked as in Q&A (a quote joined with "..." must match part by part, in order, and support must quote the claim's own numbers). Each claim is marked "now" (what the rule is today) or "change" (proposed, announced or coming), and only a "now" claim can be false, since today's law can't disprove a proposal. A supporting stage decides the verdict in this order: blocked, in effect, final not effective, proposed, announced, because printed law may be the very text a court has stopped. Code assigns the verdict from the tracker stage of the supporting evidence. "False" needs a checked quote from the law in effect that contradicts the claim, with no pending, announced or blocked rule supporting it. Otherwise it's "unverifiable", and the message says it may have been announced on a site we can't check (D19).
- **Profile (R1.7):** says whether the evidence or claim names the person's status. It never says a rule doesn't affect someone.
- **Groq budget:** about 2 calls per check (one to split, one to judge every claim).

**Also handle:**
- A forward that is partly true, where claims get different verdicts
- A rule blocked in only some places or for only some people
- A rule that changed stage recently, by showing the "as of" date
- "False" and "unverifiable" are different messages to the user even though they share a verdict

---

## Stage 5: Feature 6, Update alerts

**Goal:** when an official change touches the user's status, explain why it matters and what to do and not do.

| ID | Task | Done when |
|---|---|---|
| A1.1 | Watch the Federal Register | New relevant documents are picked up on schedule |
| A1.2 | Watch USCIS news | Same as above |
| A1.3 | Watch State Dept announcements | Same as above |
| A1.4 | Watch the monthly Visa Bulletin | Each new bulletin is picked up |
| A1.5 | Remove duplicates and ignore irrelevant items | One change produces one alert |
| A1.6 | Update the rule tracker (R1.3) when a stage changes | The rumor checker and Q&A use the new stage |
| A1.7 | Match changes to affected users by status and profile fields | Only affected users are alerted |
| A1.8 | Generate the explanation and the do and don't lists, with citations | Each point is traced to the source |
| A1.9 | Add a review step before high-impact alerts go out | Someone or some check approves them, and the process is written down |
| A1.10 | Build alert delivery and an alert history | Users can set preferences and see past alerts |
| A1.11 | Update rules data when a change alters a deadline | Tracker dates update, and the user is told what changed |
| A1.12 | Monitor the watchers themselves | A broken watcher raises an alarm rather than going silent |

### How it's built (2026-11-04, D26 and D27 in PROGRESS)

- **Sources:** only the Federal Register accepts our requests. USCIS, State Department and Visa Bulletin pages refuse scripts, so A1.2 to A1.4 wait for a permitted route, such as a mailbox subscribed to their official email updates, or hand entry (D26).
- **Changes:** the daily watch compares the rule tracker before and after its refresh. One rule gives at most one change per run, and a stored key stops repeats. The first run is a baseline only.
- **Explanations (A1.8):** one model call per change, from the change's own official text. Every summary, do and don't point carries a word-for-word quote that code checks, and its figures must match. The stage sentence and the stage don'ts come from the tracker, never the model.
- **Who it touches (A1.7):** statuses count only when a checked quote names them. A person matches by the statuses in their documents, leaning toward telling them. Nothing says a change doesn't affect someone.
- **Review:** every change waits for a person's approval before any alert (D27), following [REVIEWING-ALERTS.md](REVIEWING-ALERTS.md). Users can read only approved changes.
- **Delivery (A1.10):** `/alerts` shows approved changes that name the person's status, or all of them by choice, with follow-ups marked. Emails say only that there's an update and link to the page, once per change, and only for changes approved after email was turned on.
- **Deadlines (A1.11):** an approved change is noted beside the deadlines that rest on its rule or CFR section. Dates change only when a person updates `data/deadline_rules.json` from the official text, and the review list names the deadlines at stake.
- **Broken watchers:** each run is recorded. An empty or much smaller response fails the run without touching the tracker. Failures and 36 hours without a good run alarm the admin, and `/health/watchers` serves an outside uptime monitor.

**Also handle:**
- Corrections or reversals of an earlier alert, which need a follow-up alert
- Clearly separating a proposed rule from one in effect in every alert
- Email previews, which must not expose sensitive profile details
- The Visa Bulletin matters to people waiting on green cards, so match alerts to their category and priority date when known (D8)

---

## Stage 6: Feature 4, Travel planner

**Goal:** steps for leaving and returning, with risks specific to the user's profile.

| ID | Task | Done when |
|---|---|---|
| V1.1 | Take trip input: destination, dates and return port if known | Travel dates can be checked against profile dates |
| V1.2 | Build the documents checklist per status and situation | Each item is cited |
| V1.3 | Work out whether a new visa stamp is needed | The result explains why, using the user's dates |
| V1.4 | Show consulate appointment wait times | The value is cited and shown with its retrieval date |
| V1.5 | Flag profile-specific risks, such as a recent job change or an expiring petition | Each risk names the fact that triggered it |
| V1.6 | Check documents against the travel dates | Anything expiring during or soon after the trip is flagged |
| V1.7 | Link to current travel restrictions and consular rules | Sources are status-labeled, with "as of" dates |
| V1.8 | Route high-risk trips to a DSO or attorney | Pending petitions, past violations and similar cases always trigger it |
| V1.9 | Build the plan screen, with leave and return steps | A plan can be saved and is rechecked if rules change |
| V1.10 | Test with realistic trip scenarios | Results are reviewed by a qualified person |

### How it's built (2026-12-28, D28 to D31 in PROGRESS)

- **No model in the plan.** Like the tracker, every step, date and risk comes from code and `data/travel_rules.json`. Each rule holds its statuses, the condition that triggers it, its citation and link. A plan costs no Groq calls. A "ask about this trip" link can hand the trip to Q&A, which cites as usual.
- **Sources:** travel.state.gov, CBP and USCIS pages refuse scripts (D19), so rules rest on stored regulations and the US Code: 22 CFR 41.112 (revalidation), 8 CFR 214.2(f)(13) (F-1 re-entry), 8 CFR 245.2(a)(4)(ii) (pending I-485 and travel), 8 CFR 223 and 212.5(f) (reentry permits, refugee travel documents, advance parole), 8 CFR 211.1(a)(2) and 8 U.S.C. 1101(a)(13)(C) (permanent residents' trips), 8 U.S.C. 1182(a)(7)(B) and (a)(9)(B) (passport validity, unlawful presence). Each is a pointer to check against the stored text before it's used. A step with no stored source isn't shown; the plan says what it couldn't check instead.
- **Trip input (V1.1):** leave date, return date, destination country (only used for revalidation and travel restrictions), return port if known. Dates use the tracker's engine and the person's time zone.
- **Document checks (V1.6):** every confirmed end date (passport, visa, I-94, I-20, DS-2019, EAD, I-797, green card) is compared with the return date. Expiring before return is urgent; within the period a rule names after return is a warning. Tracker deadlines that fall during the trip are listed too, so the trip and the tracker never disagree.
- **New visa stamp (V1.3):** needed when the visa is expired or its class differs from the current status on the return date, unless automatic revalidation may apply (destination Canada, Mexico or adjacent islands, trip under 30 days, other conditions from 22 CFR 41.112(d)). Revalidation is shown as "may apply", with its conditions listed, never as a promise. Adjacent islands follow 8 U.S.C. 1101(b)(5): the islands it names, plus the British, French and Dutch Caribbean territories it covers by description, never Cuba.
- **Status rules (V1.2, V1.5):** F-1 (travel signature on the return date, and on OPT a valid EAD), H-1B (I-797 valid on return, a job-end date before return is a risk), permanent residents (trip day count against 180 days and 1 year), pending I-485 (advance parole). Each risk names the profile fact that triggered it. Other statuses get document checks only, with a note that more rules may apply.
- **Referrals (V1.8):** always shown, and steps replaced by a referral, for pending I-485 without advance parole (unless the rule's H or L exception is confirmed), asylum applicants and asylees, refugees going to their home country, TPS, DACA, parolees, anyone with no current status or a past overstay, and anyone in proceedings.
- **Wait times (V1.4):** travel.state.gov refuses scripts, so no number is shown: the plan links to the State Department's wait-time page and says it couldn't check it (D29).
- **Restrictions (V1.7):** presidential proclamations and court orders already in the rule tracker, with their stage labels. Nothing enters the tracker without review (D23).
- **Saving and rechecking (V1.9):** a plan is saved only when the person saves it, with its dates, destination and return port (D28), private to its owner and deleted with the account. The answers to the risk questions (pending I-485, advance parole, proceedings or overstay) are never stored, so they're asked again each time. A saved plan is worked out again each time it opens, and approved changes to its rules are noted beside the steps they touch, as the tracker does (A1.11).
- **Testing (V1.10):** `tests/travel_scenarios.json`, about 20 trips across statuses, each with the expected steps, risks and referral, run in unit tests. Review by a qualified person waits on D7.

**Points to verify against primary sources:**
- Automatic visa revalidation rules
- Rules on where a visa can be applied for, including third-country stamping
- Interview waiver eligibility
- Travel rules for statuses where leaving can be especially risky, including pending I-485, advance parole, asylum, refugee travel documents, TPS, DACA, past overstays, and long trips by permanent residents
- Whether consulate wait times can be automatically retrieved from the State Dept, and how often they update

---

## Decisions needed

| ID | Decision | Recommendation |
|---|---|---|
| D8 | Who gets Visa Bulletin alerts | Users with a matching category, plus anyone who opts in |
| D9 | Who reviews high-impact alerts | Name a person or service before alerts launch |
| D10 | Which alert channels to offer | Email and in-app first |
| D11 | Which countries the travel planner covers at launch | Start with the most common destinations among users, and say "not found" for the rest |
| D28 | Whether travel plans are saved | Decided: the full trip, when the person saves it. See PROGRESS |
| D29 | Consulate wait times (V1.4) | Decided: a link, no number. See PROGRESS |
| D30 | Which statuses get travel rules first | Decided: F-1, H-1B, permanent residents, pending I-485. See PROGRESS |
| D31 | Countries (replaces D11) | Decided: the same checks everywhere. See PROGRESS |
| D23 | How court orders and presidential actions enter the rule tracker | Decided: from a reviewed file only. See PROGRESS |
| D24 | Whether the rumor checker opens pasted links | Decided: official links only, matched to stored sources. See PROGRESS |
| D25 | Where court opinions come from | Decided: govinfo USCOURTS with a free key. See PROGRESS |

---

## Definition of done

- [ ] Every rumor claim gets one of the six verdicts, with a citation and "as of" date
- [ ] One shared rule tracker feeds Q&A, rumors, alerts and travel
- [ ] Alerts reach only affected users, and a failed watcher raises an alarm
- [ ] Travel plans use the user's exact dates and name each risk's cause
- [ ] Proposed, blocked and in-effect rules are never blended
