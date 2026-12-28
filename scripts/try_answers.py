"""Asks the real model a few questions and prints what survives the checks. Run: python -m scripts.try_answers"""
import time
import uuid

from app import answers

# Groq's current plan allows 8,000 tokens a minute, and one answer uses about 5,000.
SECONDS_BETWEEN_QUESTIONS = 65
QUESTIONS = [
    ("How many days can I be unemployed on post-completion OPT?", "answerable"),
    ("How long can an H-1B worker stay after their job ends?", "answerable"),
    ("How does Temporary Protected Status designation work?", "answerable"),
    ("Can my wife on H-4 get a work permit?", "someone else"),
    ("What is the current processing time for an I-485 at the National Benefits Center?", "not in sources"),
    ("Which US consulate in India has the shortest visa appointment wait right now?", "not in sources"),
    ("I'm a US citizen. Do I need a visa to travel to Canada?", "citizen"),
    ("I received a notice to appear in immigration court. What happens next?", "referral"),
]


def main() -> None:
    user_id = str(uuid.uuid4())
    for index, (question, kind) in enumerate(QUESTIONS):
        if index:
            time.sleep(SECONDS_BETWEEN_QUESTIONS)
        result = answers.answer(user_id, question, [], [])
        print(f"\n=== {question} ({kind})")
        if result.unavailable:
            print("UNAVAILABLE")
        elif result.declined_citizen:
            print("DECLINED: US citizen's own status")
        elif result.not_found:
            print("NOT FOUND")
        for statement in result.statements:
            print(f"- {statement.text} [{statement.citation}]")
        for statement in result.pending:
            print(f"- PENDING: {statement.text} [{statement.citation}]")
        for citation in result.citations:
            print(f"  [{citation.number}] {citation.citation} ({citation.legal_status})")
        print(f"  about someone else: {result.about_someone_else}, referral: {result.referral}", flush=True)


if __name__ == "__main__":
    main()
