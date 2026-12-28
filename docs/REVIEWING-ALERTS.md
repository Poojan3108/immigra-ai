# Reviewing update alerts

Every change the watcher finds waits here until a person approves it (D27). Users never see a change that hasn't been approved: the database only shows them approved rows.

**Who reviews:** not named yet (D9). Until someone is named, nothing is approved and no alert goes out.

## Steps

1. Run `python -m scripts.review_changes` to list pending changes. Each one shows its stage, the official link, the statuses found, the summary, and the do and don't lists, each with the quote it rests on.
2. Open the official link and read the document itself, not just the quotes.
3. Check the **stage**. It comes from the rule tracker, not from the model. A proposal must read as a proposal, and a final rule must show its effective date. If a court order or a presidential action is involved, its entry in `data/tracked_actions.json` must already be checked.
4. Check the **statuses**. Is everyone the document covers listed, and nobody it doesn't? Fix the list with `--statuses F-1,F-2,J-1` on approval. Codes are in the `status_types` table. If no status fits, leave it empty: only people who asked for every change will see it.
5. Check the **tracked deadlines that may change**, listed under the change. Deadline dates come from `data/deadline_rules.json`, never from the model. If the change alters one (a new number of days, a new effective date, a court order stopping it), update that file from the official text first, run the tests, and only then approve. Approved changes are also noted beside those deadlines on each person's tracker page.
6. Check every **summary, do and don't** point against its quote and the document. Reject the change if any point is wrong or misleading. Rejecting is always safe. Wording can't be edited here yet.
7. Approve or reject:
   - `python -m scripts.review_changes approve <id> --by <your name>`
   - `python -m scripts.review_changes reject <id> --by <your name>`

## Rules

- Approve only what you've read in the official source.
- A change with no explanation yet can't be approved. It gets one on the next watcher run.
- A reversal, such as a court order being lifted, arrives as a new change. Review it the same way. Approving it sends a follow-up to the people who got the first alert.
- If you're unsure whether a point is legal advice, reject the change and ask an attorney.
