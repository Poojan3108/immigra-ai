# Breakdown 1: Profile, Q&A, Deadline Tracker

Features 1, 3 and 2, built in that order. This is the first version of the product.

**Scope:** every non-citizen immigration status, from the first version. This replaces the brief's F-1 and H-1B scope. See "Status coverage" below.

**Rule for this file:** it holds the plan. Task status lives in [PROGRESS.md](PROGRESS.md), using the task IDs below.

**Immigration rules:** any rule value named here is a pointer to check, not a fact to build from. Confirm each one against a primary source at build time, because rules change.

---

## Status coverage

**In scope:** anyone who isn't a US citizen, and questions about their situation.

| Group | Examples |
|---|---|
| Students and exchange | F-1, OPT, STEM OPT, M-1, J-1 and dependents |
| Work | H-1B, H-2A, H-2B, H-3, H-4, L-1, L-2, O-1, O-3, P, R, TN, TD, E-1, E-2, E-3 |
| Visitors and transit | B-1, B-2, ESTA/Visa Waiver, C, D |
| Family and fiancé(e) | K-1, K-3, V and pending family petitions |
| Green card path | Pending I-140, pending I-485, conditional residents, lawful permanent residents, naturalization applicants |
| Humanitarian | Asylum seekers and asylees, refugees, TPS, DACA, parolees, U, T, VAWA, SIJ |
| Diplomatic and other | A, G, I, NATO, S |
| No current status | Out of status, overstayed, undocumented, in removal proceedings |

**Out of scope:** a US citizen's own status. A citizen asking about a non-citizen's situation, such as sponsoring a spouse, is in scope.

**How coverage works:**
- **Q&A:** answers questions on every status above from the first version, always with a citation or "not found".
- **Profile:** captures core fields from any immigration document, with detailed field lists added by priority.
- **Tracker:** shows printed expiry dates for any status. Rule-based deadlines are added status by status, starting with F-1 and H-1B.

---

## Stage 0: Foundation

Needed by all three features.

| ID | Task | Done when |
|---|---|---|
| F0.1 | Decide the open questions below and record them in PROGRESS.md | Each one has a recorded decision |
| F0.2 | Set up the project, repo, environments and secrets handling | The app runs locally and no secrets are in the repo |
| F0.3 | Add user accounts and authentication | A user can only ever reach their own data |
| F0.4 | Design a profile data model that treats status as data | Adding a status needs no change to core tables |
| F0.5 | Build delete-my-data | Every stored field for a user is removed, and a test proves it |
| F0.6 | Set logging rules | Document contents and profile fields never reach logs, and a test proves it |
| F0.7 | Add a standing "information, not legal advice" notice | It appears wherever answers or risk flags appear |

---

## Stage 1: Feature 1, Profile from documents

**Goal:** the user uploads documents, reviews what was extracted, and only confirmed fields are saved.

| ID | Task | Done when |
|---|---|---|
| P1.1 | List core fields for any document, plus detailed fields per document (I-20, DS-2019, EAD, I-797, I-94, passport, visa stamp, green card, others by priority) | Unknown document types still yield core fields, and detailed types have field lists. Only allowed fields can be saved, and identity numbers (SEVIS, passport, A-number, receipt, EAD card) are never on the list (D18) |
| P1.2 | Collect sample documents, using synthetic or redacted copies only | Each document type has samples, with no real personal data in the repo |
| P1.3 | Build the upload flow with file type and size checks | Bad files are rejected with a clear message |
| P1.4 | Detect the document type | The type is identified, or the user is asked to choose |
| P1.5 | Extract fields into a structured format | Each field has a value or is marked as not found, and is never guessed |
| P1.6 | Build the review and confirm screen | The user can edit every field, and nothing saves without confirmation |
| P1.7 | Delete raw files after extraction | Tests confirm deletion on success, failure and abandoned uploads |
| P1.8 | Merge several documents into one profile | Conflicting values are shown to the user, not silently overwritten |
| P1.9 | Build profile view and edit, including adding a later document | A new I-20 or EAD updates the profile only after review |
| P1.10 | Measure extraction accuracy per field on the samples, comparing Groq vision with our own OCR plus a Groq text model | Accuracy is reported, especially for dates, and the document reading method is chosen |

**Constraints from Groq and Vercel (checked 2026-11-01, recheck at build time):**
- Groq's vision models are preview or limited preview, and its docs list preview models for evaluation only. Production use needs a production model or our own OCR.
- Groq's vision docs don't mention PDFs and allow 3 to 5 images per request, so PDF pages must be converted to images and sent in batches.
- Groq's model list has no embedding models, so Q1.4 needs an open embedding model run elsewhere.
- Vercel's upload size limit for Python functions was unclear in its docs, and may be as low as 4.5 MB. Confirm it in P1.3 before choosing the upload design.

**Also handle:**
- Poor scans, photos, rotated pages and multi-page PDFs
- The I-94 showing "D/S" instead of a date, which must be stored as is and not converted to a date
- Date formats, such as the day-first dates on some passports and visas
- Several I-20s for one person, and which one is current

**Scope note:** employer documents are decision D5.

---

## Stage 2: Feature 3, Personalized Q&A

**Goal:** answers that use the user's confirmed profile and cite an official source, or say "not found".

### 2a. Official source library

Feature 3 can't be better than this library, and features 2, 4, 5 and 6 reuse it.

| ID | Task | Done when |
|---|---|---|
| Q1.1 | List the sources to include (USCIS and its Policy Manual, State Dept and its Foreign Affairs Manual, SEVP/Study in the States, CBP, ICE, EOIR, Department of Labor, federal statutes and regulations) | A reviewed list covers every group in "Status coverage" |
| Q1.2 | Ingest the sources, storing URL, section and retrieval date | Any passage can be traced to its exact source |
| Q1.3 | Add a status label to each source: in effect, proposed, blocked or superseded | Pending rules can't be presented as rules in effect |
| Q1.4 | Build search over the library | The right passages are found for the test questions in Q3.1 |
| Q1.5 | Add a refresh process | Changed pages are detected and old text is replaced |

### 2b. Answering

| ID | Task | Done when |
|---|---|---|
| Q2.1 | Build the chat interface | The user can ask questions and follow up |
| Q2.2 | Give answers the relevant profile fields, sending only what is needed | Answers reflect the user's own dates and status |
| Q2.3 | Require citations, and link each claim to its source | Every cited passage actually supports the claim |
| Q2.4 | Build the "not found" path, checked by the app before an answer is shown | With no supporting source, the assistant says it doesn't know and doesn't guess, including from the language model's general knowledge. If only part of a question is supported, it answers that part and says which part it couldn't find |
| Q2.5 | Route high-risk topics to a DSO or immigration attorney | Status violations, RFEs, denials and law enforcement contact all trigger it |
| Q2.6 | Handle questions about any status other than the user's own, such as a spouse's H-4 | The answer is clearly not based on the user's own profile |
| Q2.7 | Show which profile facts an answer relied on | The user can spot an answer based on an outdated field |
| Q2.8 | Have the app calculate any date or day count, not the language model | Dates in answers match the calculation engine in T1.1 |
| Q2.9 | Answer without uploaded documents, asking for the user's status when it matters | Users with no documents or profile still get cited answers |
| Q2.10 | Handle questions from people with no current status or in removal proceedings | They get cited information on rights and options, plus a referral to an immigration attorney or accredited representative, without judgment |
| Q2.11 | Decline a citizen's questions about their own status | The reply is clear and still helps with questions about a non-citizen |

### 2c. Testing

| ID | Task | Done when |
|---|---|---|
| Q3.1 | Build a test set of real questions with expected answers and sources, including unanswerable ones | The set covers every group in "Status coverage", and results are reported per group |
| Q3.2 | Run the test set automatically on any change | Citation accuracy, wrong-answer rate and "not found" rate are reported. Lowering wrong answers takes priority over lowering "not found" replies, and any invented answer to an unanswerable question fails the run |
| Q3.3 | Get answers reviewed by a DSO or immigration attorney | Review findings are recorded and fixed |

---

## Stage 3: Feature 2, Deadline and risk tracker

**Goal:** exact dates and warnings, calculated from the confirmed profile.

| ID | Task | Done when |
|---|---|---|
| T1.1 | Build a date calculation engine in ordinary code, with no language model involved | Unit tests cover boundaries, leap years and time zone issues |
| T1.2 | Store each rule as data with its source and effective date | A rule change means a data update, and each deadline can show its source |
| T1.3 | Track OPT and EAD expiry | Dates match the profile exactly |
| T1.4 | Track unemployment days used and remaining | The count is exact, and the inputs are visible to the user |
| T1.5 | Track travel signature validity | The result accounts for whether the user is on OPT |
| T1.6 | Track passport validity and the I-94 date | "D/S" is handled correctly |
| T1.7 | Track H-1B petition validity | Dates match the I-797 |
| T1.8 | Track cap-gap windows | Dates follow the current regulation |
| T1.9 | Flag mismatches between documents | Each flag names the two fields and values, and explains why it matters |
| T1.10 | Build the tracker screen | Upcoming dates are sorted, with each one's source |
| T1.11 | Send warnings before deadlines | Reminders arrive once at each set interval and contain no sensitive details |
| T1.12 | Handle missing data | The tracker says what it can't calculate and doesn't estimate |
| T1.13 | Connect the tracker to Q&A | Q&A and the tracker never give different dates |
| T1.14 | Track printed expiry dates for any status | Any confirmed expiry date gets a warning, with no status-specific rules needed |
| T1.15 | Say when a status has no rule-based deadlines yet | The tracker says so and doesn't imply the user has no other deadlines |

**Points to verify against primary sources (T1.2), checked 2026-11-03 against eCFR text dated 2026-10-14:**
- Unemployment limits: 90 days on post-completion OPT, 150 in total with the STEM extension (8 CFR 214.2(f)(10)(ii)(E))
- Travel signature: on OPT, signed within the last six months (8 CFR 214.2(f)(13)(ii)). Not on OPT, the regulation sets no period, so the tracker doesn't give one
- Cap-gap: until April 1 of the fiscal year requested, or the petition start date if earlier (8 CFR 214.2(f)(5)(vii))
- Fixed-date admission has replaced D/S for new F-1 admissions since 2026-09-15 (91 FR 44976), with 30 days after the program or OPT ends (8 CFR 214.2(f)(5)(v))

---

## Gaps in the brief

These need an answer or a design choice before the affected task starts.

1. **Unemployment days can't come from documents.** The count depends on employment start and end dates, so the user must enter them, or the tracker must import them some other way. Affects T1.4.
2. **The brief's I-94 mismatch example often won't apply.** It describes an I-94 date differing from the I-20 end date, but F-1 I-94s have typically said "D/S" with no date. Affects T1.9.
3. **"Discard raw files" must include outside services.** If documents go to an external OCR or AI provider, that provider's retention terms decide whether the promise holds. Affects P1.5 and P1.7.
4. **Immigration status itself is sensitive data.** A stored record showing someone has no status or is in proceedings could harm them if exposed or demanded. See D15. Affects F0.3, F0.5 and Q2.10.
5. **Saved chats can hold sensitive data.** Users may type personal details into questions, so chat history needs its own retention and deletion rules. Affects F0.5.

---

## Decisions needed (Stage 0)

| ID | Decision | Recommendation |
|---|---|---|
| D1 | Tech stack and hosting | **Decided:** Python only (FastAPI with server-rendered pages), Postgres on Supabase, hosted on Vercel |
| D2 | AI and OCR providers | **Decided:** open models on Groq, called through one replaceable module, with Zero Data Retention on. Document reading method is settled in P1.10 |
| D3 | Other-status questions in the first version | **Decided:** answer for every non-citizen status |
| D15 | Whether Q&A can be used without an account | **Decided:** an account is required. Keep account data to a minimum, because every account is linked to immigration questions |
| D16 | Order for adding rule-based deadlines after F-1 and H-1B | Use the most-asked statuses from real usage |
| D4 | Chat history retention | Let users delete chats, and set a default expiry |
| D5 | Employer documents in the first version | Leave out, except the I-797 |
| D6 | Web, mobile or both | Web first, with mobile-friendly upload |
| D7 | Legal review: who reviews answers and the disclaimer | Line up a reviewer before any public release |

---

## Definition of done

- [ ] A user can upload documents, confirm fields, and see that raw files are gone
- [ ] Every Q&A answer cites a source that supports it, or says "not found"
- [ ] High-risk topics always point to a DSO or attorney
- [ ] All deadlines are calculated in code and tested, and match across Q&A and the tracker
- [ ] A user can delete all their data
- [ ] Q&A passes its tests for every group in "Status coverage"
- [ ] Adding rule-based deadlines for a new status needs no core rebuild
- [ ] A security and privacy review is complete, and a qualified person has reviewed the answers
