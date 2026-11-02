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

---

## Definition of done

- [ ] Every rumor claim gets one of the six verdicts, with a citation and "as of" date
- [ ] One shared rule tracker feeds Q&A, rumors, alerts and travel
- [ ] Alerts reach only affected users, and a failed watcher raises an alarm
- [ ] Travel plans use the user's exact dates and name each risk's cause
- [ ] Proposed, blocked and in-effect rules are never blended
