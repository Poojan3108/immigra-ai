"""Travel plans from the confirmed profile (Feature 4). No language model is involved.

Every step, risk and date comes from code and data/travel_rules.json, each with its source. Anything that can't be
checked is said, never guessed. Risky situations always get a referral to a DSO or attorney (V1.8).
"""
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import date
from functools import cache
from pathlib import Path

from app import dates, deadlines
from app.db import user_transaction
from app.deadlines import Source, Unavailable

RULES_FILE = Path(__file__).parent.parent / "data" / "travel_rules.json"
ACTIONS_FILE = Path(__file__).parent.parent / "data" / "tracked_actions.json"
MAX_TEXT = 80

# EAD categories that say something about travel risk, as letter and number ("(c)(9)" and "C09" are both C9).
EAD_CATEGORIES = {
    "A3": "refugee",
    "A5": "asylee",
    "A12": "TPS",
    "C19": "TPS",
    "C8": "asylum applicant",
    "C33": "DACA",
    "C11": "parolee",
    "C9": "pending I-485",
}
# Words in a status that mean leaving can put it at risk, so the plan is replaced by a referral.
REFERRAL_WORDS = {
    "ASYL": "asylum",
    "REFUGEE": "refugee status",
    "TPS": "TPS",
    "TEMPORARY PROTECTED": "TPS",
    "DACA": "DACA",
    "DEFERRED ACTION": "deferred action",
    "PAROLE": "parole",
}
F_AND_J = ("F-1", "F-2", "J-1", "J-2")


@dataclass
class Trip:
    leave_on: date
    return_on: date
    destination: str = ""
    return_port: str = ""


@dataclass
class Answers:
    """Questions asked with each plan. They aren't stored, even when the trip is."""
    pending_i485: bool = False
    advance_parole: bool = False
    risk_history: bool = False


@dataclass
class Item:
    level: str  # "stop", "warn", "ok" or "info"
    label: str
    detail: str
    based_on: str = ""
    source: Source | None = None


@dataclass
class Plan:
    trip: Trip
    days_away: int
    statuses: list[str] = field(default_factory=list)
    referrals: list[str] = field(default_factory=list)
    steps_hidden: bool = False
    items: list[Item] = field(default_factory=list)
    checklist: list[Item] = field(default_factory=list)
    during_trip: list[deadlines.Deadline] = field(default_factory=list)
    unavailable: list[Unavailable] = field(default_factory=list)
    needs_visa: bool = False
    statuses_without_rules: list[str] = field(default_factory=list)


@cache
def _data() -> dict:
    return json.loads(RULES_FILE.read_text(encoding="utf-8"))


def rule(name: str) -> dict:
    return _data()["rules"][name]


def _source(name: str) -> Source:
    raw = rule(name)
    return Source(raw["citation"], raw.get("url"))


def wait_times_url() -> str:
    return _data()["wait_times_url"]


def travel_page_url() -> str:
    return _data()["travel_page_url"]


def ead_category(values: dict[str, str]) -> str:
    match = re.fullmatch(r"([AC])0*(\d{1,2})", re.sub(r"[^A-Z0-9]", "", values.get("ead_category", "").upper()))
    return f"{match.group(1)}{match.group(2)}" if match else ""


def _normal_place(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z ]", " ", text.lower().replace("ç", "c"))).strip()


def _upper_first(text: str) -> str:
    return text[:1].upper() + text[1:]


def _lower_first(text: str) -> str:
    """"Your EAD expires" becomes "your EAD expires", but "OPT end date" stays as it is."""
    return text if text[1:2].isupper() else text[:1].lower() + text[1:]


def is_permanent_resident(values: dict[str, str], statuses: list[str]) -> bool:
    if any(key.startswith("green_card_") for key in values):
        return True
    return any("PERMANENT RESIDENT" in status.upper() or status.upper() in {"LPR", "CR", "CONDITIONAL RESIDENT"} for status in statuses)


def check_trip(trip: Trip, today: date) -> list[str]:
    """Problems with the trip's own details, as messages for the form."""
    errors = []
    if trip.return_on < trip.leave_on:
        errors.append("The return date can't be before the leave date.")
    if trip.return_on < today:
        errors.append("The return date has already passed.")
    if trip.leave_on > dates.add_months(today, 36):
        errors.append("The leave date is more than three years away.")
    if len(trip.destination) > MAX_TEXT or len(trip.return_port) > MAX_TEXT:
        errors.append(f"Keep the destination and port under {MAX_TEXT} characters.")
    return errors


def _referrals(values: dict[str, str], statuses: list[str], answers: Answers) -> list[str]:
    found = []
    category = EAD_CATEGORIES.get(ead_category(values))
    if category and category != "pending I-485":
        found.append(f"Your EAD category is for {category}. Leaving the US can affect this, and some trips can end it.")
    for status in statuses:
        for word, name in REFERRAL_WORDS.items():
            reason = f"Your documents show {name}. Leaving the US can affect this, and some trips can end it."
            if word in status.upper() and reason not in found:
                found.append(reason)
    if answers.risk_history:
        found.append(
            "You said you're in removal proceedings, or have overstayed or been out of status. Leaving can bar you "
            "from coming back for years, so get advice before you book anything."
        )
    return found


def _document_dates(values: dict[str, str], sources: dict[str, str], trip: Trip, plan: Plan, nonimmigrant: bool, on_opt: bool) -> None:
    """Each printed end date compared with the return date (V1.6)."""
    for key, label in deadlines.PRINTED_ENDS.items():
        # The visa and I-94 have their own checks below, and a green card has its own rule.
        if key in ("visa_expiry", "i94_admit_until", "green_card_expiry", "valid_until"):
            continue
        # On OPT the program has already ended; the OPT dates and EAD are what count.
        if key == "i20_program_end" and on_opt:
            continue
        end = dates.parse_date(values.get(key))
        if end is None:
            continue
        document = sources.get(key) or "your document"
        based_on = f"{label}: {dates.readable(end)}, and you plan to return on {dates.readable(trip.return_on)}"
        if end < trip.return_on:
            # An EAD matters for coming back only on OPT; otherwise it's about working after return.
            level = "warn" if key == "ead_expiry" and not on_opt else "stop"
            plan.items.append(Item(
                level, f"Ends before you come back: {_lower_first(label)}",
                "Sort this out before you travel. Coming back usually needs this document to be valid."
                if level == "stop" else "You may not be able to work when you're back until it's renewed.",
                based_on, Source(f"Your {document}"),
            ))
        elif key == "passport_expiry" and nonimmigrant and end < dates.add_months(trip.return_on, rule("passport_six_months")["months"]):
            plan.items.append(Item(
                "warn", "Your passport expires within six months of your return",
                rule("passport_six_months")["text"], based_on, _source("passport_six_months"),
            ))


def _visa(values: dict[str, str], rows: list[tuple[str, str, str | None]], statuses: list[str], trip: Trip, plan: Plan) -> None:
    """Whether a new visa stamp is likely needed (V1.3), with automatic revalidation shown as "may apply"."""
    expiry = dates.parse_date(values.get("visa_expiry"))
    if expiry is None:
        plan.unavailable.append(Unavailable(
            "Whether you need a new visa",
            "We don't have a visa in your profile. If you need one to come back, upload a photo of your visa stamp. "
            "Some nationalities and statuses don't need one.",
            _source("visa_needed"),
        ))
        return
    visa_codes = deadlines.statuses_in([row for row in rows if row[0] == "visa_class"])
    # The status shown on documents other than the visa, such as an I-797 after a change of status.
    current = deadlines.statuses_in([row for row in rows if row[0] != "visa_class"])
    changed = bool(visa_codes) and bool(current) and not set(visa_codes) & set(current)
    reasons = []
    if expiry < trip.return_on:
        reasons.append(f"your visa expires on {dates.readable(expiry)}, before you return")
    if changed:
        reasons.append(f"your visa is for {', '.join(visa_codes)} but your documents show {', '.join(current)}")
    if not reasons:
        plan.items.append(Item(
            "ok", "Your visa is still valid on your return date",
            "A visa is for entering. It doesn't decide how long you can stay; your I-94 does.",
            f"Visa expires {dates.readable(expiry)}, return {dates.readable(trip.return_on)}", _source("visa_needed"),
        ))
        passport = dates.parse_date(values.get("passport_expiry"))
        if passport and passport < expiry:
            plan.items.append(Item(
                "info", "Your visa outlasts your passport", rule("visa_in_old_passport")["text"],
                f"Passport expires {dates.readable(passport)}, visa {dates.readable(expiry)}", _source("visa_in_old_passport"),
            ))
        return
    revalidation = _revalidation(values, statuses, trip)
    if revalidation:
        plan.items.append(revalidation)
        return
    plan.needs_visa = True
    plan.items.append(Item(
        "stop", "You'll likely need a new visa to come back",
        "Book a visa appointment at a US consulate well ahead. Wait times change, so check them before you book your trip.",
        _upper_first(" and ".join(reasons)), _source("visa_needed"),
    ))


def _revalidation(values: dict[str, str], statuses: list[str], trip: Trip) -> Item | None:
    raw = rule("revalidation")
    place = _normal_place(trip.destination)
    student = bool(set(statuses) & set(F_AND_J))
    days = (trip.return_on - trip.leave_on).days
    contiguous = place in raw["contiguous"]
    island = student and place in raw["adjacent_islands"] and place not in raw["excluded_islands"]
    if not (contiguous or island) or days > raw["max_days"]:
        return None
    i94 = values.get("i94_admit_until", "").strip().upper()
    i94_date = dates.parse_date(i94)
    i94_ok = i94 in deadlines.DURATION_OF_STATUS or (i94_date is not None and i94_date >= trip.return_on)
    passport = dates.parse_date(values.get("passport_expiry"))
    met = [
        f"Your trip is {days} days, within {raw['max_days']}",
        f"{trip.destination.strip()} is {'next to the US' if contiguous else 'an adjacent island'}",
    ]
    unmet = []
    (met if i94_ok else unmet).append("Your I-94 is still valid on your return date" if i94_ok else "We need an I-94 valid on your return date")
    if passport:
        (met if passport >= trip.return_on else unmet).append(
            "Your passport is valid on your return date" if passport >= trip.return_on else "Your passport expires before you return"
        )
    else:
        unmet.append("We don't have your passport's expiry date")
    if unmet:
        return Item(
            "stop", "You'll likely need a new visa to come back",
            "A short trip next door can sometimes use an expired visa, but some conditions aren't met: " + "; ".join(unmet) + ".",
            "; ".join(met), Source(raw["citation"], raw["url"]),
        )
    return Item(
        "warn", "Automatic visa revalidation may let you come back without a new visa",
        "It may apply only if all of these are also true, which we can't check: " + "; ".join(raw["cannot_check"]) +
        ". Ask your DSO or attorney before relying on it.",
        "; ".join(met), Source(raw["citation"], raw["url"]),
    )


def _f1(values: dict[str, str], trip: Trip, plan: Plan) -> None:
    raw = rule("f1_absence")
    if trip.return_on > dates.add_months(trip.leave_on, raw["months"]):
        plan.items.append(Item(
            "warn", "This trip is longer than five months", raw["text"] + " A longer absence can affect your status, so ask your DSO first.",
            f"{dates.readable(trip.leave_on)} to {dates.readable(trip.return_on)}", _source("f1_absence"),
        ))
    signed = dates.parse_date(values.get("i20_travel_signature_date"))
    if deadlines.on_opt(values):
        raw = rule("opt_reentry")
        plan.checklist.append(Item("info", "Your EAD and your I-20 with a recent travel signature", raw["text"], "", _source("opt_reentry")))
        if signed is None:
            plan.items.append(Item("warn", "Get your I-20 signed for travel", raw["text"], "We don't have a travel signature date", _source("opt_reentry")))
        else:
            lasts = dates.add_months(signed, raw["months"])
            if lasts < trip.return_on:
                plan.items.append(Item(
                    "stop", "Your travel signature will be too old when you come back", raw["text"] + " Ask your DSO for a new signature before you leave.",
                    f"Signed {dates.readable(signed)}, so it counts until {dates.readable(lasts)}; you return {dates.readable(trip.return_on)}",
                    _source("opt_reentry"),
                ))
            else:
                plan.items.append(Item("ok", "Your travel signature still counts on your return date", raw["text"],
                                       f"Signed {dates.readable(signed)}, counts until {dates.readable(lasts)}", _source("opt_reentry")))
        ead = dates.parse_date(values.get("ead_expiry"))
        if ead is None:
            plan.items.append(Item("warn", "We don't have your EAD", raw["text"], "No EAD expiry date in your profile", _source("opt_reentry")))
    else:
        raw = rule("f1_reentry_signature")
        plan.checklist.append(Item("info", "Your I-20 endorsed for re-entry", raw["text"], "", _source("f1_reentry_signature")))
        if signed is not None:
            plan.unavailable.append(Unavailable(
                "How long your travel signature lasts",
                "The regulation says your I-20 must be endorsed for re-entry, but it doesn't say how long a signature lasts "
                f"when you're not on OPT. Yours was signed {dates.readable(signed)}. Ask your DSO whether it's recent enough.",
                _source("f1_reentry_signature"),
            ))


def _h1b(values: dict[str, str], trip: Trip, plan: Plan) -> None:
    approval = dates.parse_date(values.get("i797_valid_until"))
    if approval is None:
        plan.unavailable.append(Unavailable(
            "Whether your H-1B approval covers your return", "We don't have your I-797 approval notice. Upload it to check this."
        ))
    else:
        plan.checklist.append(Item("info", "Your I-797 approval notice", "Carry the original, along with a recent pay stub or employer letter if you have one.",
                                   f"Approval ends {dates.readable(approval)}", Source("Your I-797")))
    last_day = dates.parse_date(values.get("entered_last_work_day"))
    if last_day is not None:
        plan.referrals.append(
            f"You told us your last day of work was {dates.readable(last_day)}. H-1B re-entry is to resume work for your "
            "employer, so talk to an immigration attorney before you travel."
        )


def _permanent_resident(values: dict[str, str], trip: Trip, plan: Plan) -> None:
    days = plan.days_away
    raw = rule("lpr_one_year")
    if trip.return_on >= dates.add_months(trip.leave_on, raw["months"]):
        plan.items.append(Item(
            "stop", "A trip of a year or more needs more than a green card", raw["text"] + " " + rule("reentry_permit")["text"],
            f"{days} days away", _source("lpr_one_year"),
        ))
        plan.referrals.append("A trip of a year or more can put your permanent residence at risk. Talk to an immigration attorney first.")
    elif days > rule("lpr_180_days")["days"]:
        plan.items.append(Item(
            "warn", "More than 180 days away", rule("lpr_180_days")["text"] + " Long trips can also raise questions about whether you've given up your residence.",
            f"{days} days away", _source("lpr_180_days"),
        ))
    card = dates.parse_date(values.get("green_card_expiry"))
    if card is not None and card < trip.return_on:
        plan.items.append(Item(
            "stop", "Your green card expires before you come back", rule("green_card_valid")["text"],
            f"Card expires {dates.readable(card)}, return {dates.readable(trip.return_on)}", _source("green_card_valid"),
        ))
    plan.checklist.append(Item("info", "Your green card", rule("green_card_valid")["text"], "", _source("green_card_valid")))


def _pending_i485(statuses: list[str], answers: Answers, plan: Plan) -> None:
    raw = rule("i485_abandonment")
    if answers.advance_parole:
        plan.checklist.append(Item("info", "Your advance parole document", rule("advance_parole")["text"], "", _source("advance_parole")))
        plan.items.append(Item("warn", "Check your advance parole covers the whole trip",
                               "Make sure it's still valid on your return date.", "You said you have advance parole", _source("advance_parole")))
        return
    exception = set(statuses) & set(raw["exception_statuses"])
    detail = raw["text"]
    if exception:
        detail += " " + raw["exception"] + f" Your documents show {', '.join(sorted(exception))}, so it may apply to you."
    plan.items.append(Item("stop", "Leaving could cancel your green card application", detail,
                           "You have a pending I-485 and no advance parole", _source("i485_abandonment")))
    plan.referrals.append("You have a pending green card application. Talk to an immigration attorney before you travel.")


def plan_trip(
    rows: list[tuple[str, str, str | None]], trip: Trip, answers: Answers, today: date,
    jobs: list[tuple[date, date | None]] = (),
) -> Plan:
    """rows are the confirmed profile, as profile.saved_rows returns it."""
    values: dict[str, str] = {}
    sources: dict[str, str] = {}
    for key, value, source in rows:
        values.setdefault(key, value)
        sources.setdefault(key, source or "")
    statuses = deadlines.statuses_in(rows)
    plan = Plan(trip=trip, days_away=(trip.return_on - trip.leave_on).days, statuses=statuses)
    resident = is_permanent_resident(values, statuses)
    pending = answers.pending_i485 or ead_category(values) == "C9"

    plan.referrals = _referrals(values, statuses, answers)
    plan.steps_hidden = bool(plan.referrals)
    _document_dates(values, sources, trip, plan, nonimmigrant=not resident, on_opt="F-1" in statuses and deadlines.on_opt(values))
    if not resident:
        _visa(values, rows, statuses, trip, plan)
    if pending:
        _pending_i485(statuses, answers, plan)
    if resident:
        _permanent_resident(values, trip, plan)
    if "F-1" in statuses:
        _f1(values, trip, plan)
    if "H-1B" in statuses:
        _h1b(values, trip, plan)

    # Tracker dates that fall during the trip, so the trip and the tracker never disagree.
    tracker = deadlines.track(rows, today, list(jobs))
    plan.during_trip = [d for d in tracker.deadlines if trip.leave_on <= d.due <= trip.return_on]
    covered = {"F-1", "H-1B"}
    if resident:
        covered |= set(deadlines.statuses_in([row for row in rows if (row[2] or "").lower().startswith("green card")]))
    plan.statuses_without_rules = [s for s in statuses if s not in covered and "RESIDENT" not in s.upper()]
    order = {"stop": 0, "warn": 1, "info": 2, "ok": 3}
    plan.items.sort(key=lambda item: order[item.level])
    return plan


def travel_restrictions() -> list[dict]:
    """Presidential actions a person has checked (D23). Nothing unreviewed is shown."""
    actions = json.loads(ACTIONS_FILE.read_text(encoding="utf-8")).get("actions", [])
    return [
        action for action in actions
        if action.get("kind") == "presidential_action" and action.get("checked_by") and action.get("checked_on")
    ]


# Saved plans (D28): the trip only. The answers to the risk questions are never stored.

def saved_plans(user_id: str) -> list[tuple[str, Trip]]:
    with user_transaction(user_id) as connection:
        rows = connection.execute(
            "select id, leave_on, return_on, destination, return_port from public.travel_plans order by leave_on, return_on"
        ).fetchall()
    return [(str(row_id), Trip(leave, back, destination, port)) for row_id, leave, back, destination, port in rows]


def save_plan(user_id: str, trip: Trip) -> str:
    """Saves a trip, or returns the one already saved with the same dates and places, so saving twice keeps one copy."""
    with user_transaction(user_id) as connection:
        row = connection.execute(
            "select id from public.travel_plans where leave_on = %s and return_on = %s "
            "and destination is not distinct from %s and return_port is not distinct from %s limit 1",
            (trip.leave_on, trip.return_on, trip.destination, trip.return_port),
        ).fetchone()
        if row:
            return str(row[0])
        row = connection.execute(
            "insert into public.travel_plans (user_id, leave_on, return_on, destination, return_port) "
            "values (%s, %s, %s, %s, %s) returning id",
            (user_id, trip.leave_on, trip.return_on, trip.destination, trip.return_port),
        ).fetchone()
    return str(row[0])


def delete_plan(user_id: str, plan_id: str) -> None:
    with user_transaction(user_id) as connection:
        connection.execute("delete from public.travel_plans where id = %s", (str(uuid.UUID(plan_id)),))
