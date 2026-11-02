# Breakdown 3: Community Experiences

Feature 7, built after Breakdown 2 is complete.

**Depends on:** user accounts and profile from Breakdown 1, and the Q&A and travel planner screens that may link to this content.

**Rule for this file:** it holds the plan. Task status lives in [PROGRESS.md](PROGRESS.md), using the task IDs below.

**Goal:** recent experiences from other visa holders, always labeled as anecdotal and shown separately from official guidance.

---

## Stage 7: Feature 7, Community experiences

### 7a. Getting the content

| ID | Task | Done when |
|---|---|---|
| C1.1 | Decide where experiences come from (D12) | The decision is recorded, including a legal check on any outside source |
| C1.2 | Define the experience format: type, consulate or port, date, status, outcome | Stampings, port-of-entry questions and slot availability all fit |
| C1.3 | Build submission or collection | An experience can be added in the defined format |
| C1.4 | Strip personal details automatically | Names, case numbers, SEVIS IDs and similar are removed before publishing |

### 7b. Trust and moderation

| ID | Task | Done when |
|---|---|---|
| C2.1 | Build a moderation queue and written content rules | Nothing unreviewed appears, unless D13 decides otherwise |
| C2.2 | Add reporting for bad posts | A reported post can be reviewed and removed |
| C2.3 | Detect spam and promotion, such as agents selling services | Promotional posts are held back |
| C2.4 | Flag posts that give false rule claims or risky advice | They are removed or linked to the official position |
| C2.5 | Let posters delete their own experiences | Deletion is complete, and consistent with delete-my-data |

### 7c. Display

| ID | Task | Done when |
|---|---|---|
| C3.1 | Build a separate experiences screen | Filters work for consulate, port, status, type and date |
| C3.2 | Add a permanent anecdotal label | It can't be removed or missed on any card or view |
| C3.3 | Show each experience's date, and fade or hide old ones | Stale experiences aren't presented as current |
| C3.4 | Keep experiences out of official answers | A test confirms that Q&A, rumor verdicts, alerts and travel steps never cite them as a source |
| C3.5 | Optionally link to experiences from the travel planner, in a separate labeled block | The block is visually distinct from official steps |
| C3.6 | Avoid implying odds | Small samples aren't shown as approval rates or predictions |

---

## Risks

- **Identification:** a consulate, date, job and nationality together can identify a person, even with no name. Limit how exact the detail is, and never link a post to a visible profile.
- **Sensitive statuses:** posts must never expose someone as having no status, or being in proceedings or seeking asylum. Hide these labels unless the poster chooses to show them.
- **Harmful advice:** a post may recommend something that risks status. This is the main reason for moderation.
- **Copyright and terms:** collecting from Reddit or other forums may be restricted by their terms, so C1.1 includes a legal check.
- **Low content at launch:** an empty screen is possible if submissions are the only source. Decide how to launch in D12.

---

## Decisions needed

| ID | Decision | Recommendation |
|---|---|---|
| D12 | Content source: user submissions, public forums or both | User submissions, adding public forums only after a legal check |
| D13 | Moderate before or after publishing | Before publishing |
| D14 | Whether posters must have a confirmed profile | Require an account, and show only a broad status label |

---

## Definition of done

- [ ] Every experience is labeled anecdotal, wherever it appears
- [ ] Automated tests confirm experiences never appear as a source for official answers
- [ ] Personal details are removed before anything is published
- [ ] Moderation, reporting and deletion all work
- [ ] Old experiences are clearly dated or hidden
