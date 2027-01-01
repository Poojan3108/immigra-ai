import logging
import secrets
import uuid
from datetime import date
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartParser

from app import ai, alerts, answers, auth, dates, deadlines, document_reader, profile, reminders, rule_tracker, rumors, travel, uploads, watch
from app.config import settings
from app.db import user_transaction
from app.document_fields import (
    CAP_STATUSES,
    ENTERED_FIELDS,
    ENTERED_SOURCE,
    ValueType,
    allowed_fields,
    field_label,
    field_prefixes,
)
from app.logging_config import configure_logging

configure_logging()
# By default larger uploads spill into a temp file. Raw documents must stay in memory only.
MultiPartParser.spool_max_size = uploads.MAX_REQUEST_BYTES
logger = logging.getLogger(__name__)

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"
REFRESH_COOKIE_MAX_AGE = 60 * 60 * 24 * 30
# Set by the page script, so "today" is the person's date, not the server's.
TIME_ZONE_COOKIE = "tz"
MIN_PASSWORD_LENGTH = 12

UNAVAILABLE_MESSAGE = "We couldn't reach the login service. Please try again in a few minutes."

app = FastAPI(title="Immigra.ai: The Visa Assistant")
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")


class LoginRequired(Exception):
    pass


def set_session_cookies(response: Response, session: auth.Session) -> None:
    options = {"httponly": True, "samesite": "lax", "secure": settings.app_env != "development"}
    response.set_cookie(ACCESS_COOKIE, session.access_token, **options)
    response.set_cookie(REFRESH_COOKIE, session.refresh_token, max_age=REFRESH_COOKIE_MAX_AGE, **options)


def clear_session_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE)
    response.delete_cookie(REFRESH_COOKIE)


def require_user(request: Request) -> auth.User:
    """Every page holding personal data must depend on this."""
    try:
        access_token = request.cookies.get(ACCESS_COOKIE)
        user = auth.get_user(access_token) if access_token else None
        if user:
            return user

        refresh_token = request.cookies.get(REFRESH_COOKIE)
        if refresh_token:
            session = auth.refresh(refresh_token)
            user = auth.get_user(session.access_token)
            if user:
                request.state.new_session = session
                return user
    except (auth.AuthRejected, auth.AuthUnavailable):
        pass
    raise LoginRequired


CurrentUser = Annotated[auth.User, Depends(require_user)]


@app.exception_handler(LoginRequired)
def redirect_to_login(request: Request, exc: LoginRequired) -> Response:
    response = RedirectResponse("/login", status_code=303)
    clear_session_cookies(response)
    return response


@app.exception_handler(Exception)
def unexpected_error(request: Request, exc: Exception) -> Response:
    logger.error("Unexpected %s on %s", type(exc).__name__, request.url.path)
    return PlainTextResponse("Something went wrong. Please try again.", status_code=500)


@app.middleware("http")
async def session_and_cache_headers(request: Request, call_next) -> Response:
    response = await call_next(request)
    session = getattr(request.state, "new_session", None)
    if session:
        set_session_cookies(response, session)
    # Stops browsers and proxies keeping copies of personal pages.
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "environment": settings.app_env}


@app.get("/")
def home() -> Response:
    return RedirectResponse("/account", status_code=303)


@app.get("/signup")
def signup_page(request: Request) -> Response:
    return templates.TemplateResponse(request, "signup.html")


@app.post("/signup")
def signup(request: Request, email: Annotated[str, Form()], password: Annotated[str, Form()]) -> Response:
    error = None
    if len(password) < MIN_PASSWORD_LENGTH:
        error = f"Please use a password of at least {MIN_PASSWORD_LENGTH} characters."
    else:
        try:
            session = auth.sign_up(email.strip(), password)
            if session is None:
                return templates.TemplateResponse(request, "check_email.html")
            response = RedirectResponse("/account", status_code=303)
            set_session_cookies(response, session)
            return response
        except auth.AuthRejected:
            error = "We couldn't create that account. Please check your email and password."
        except auth.AuthUnavailable:
            error = UNAVAILABLE_MESSAGE
    return templates.TemplateResponse(request, "signup.html", {"error": error, "email": email}, status_code=400)


@app.get("/login")
def login_page(request: Request) -> Response:
    return templates.TemplateResponse(request, "login.html")


@app.post("/login")
def login(request: Request, email: Annotated[str, Form()], password: Annotated[str, Form()]) -> Response:
    try:
        session = auth.sign_in(email.strip(), password)
    except auth.AuthRejected:
        error = "That email and password don't match, or the email isn't confirmed yet."
    except auth.AuthUnavailable:
        error = UNAVAILABLE_MESSAGE
    else:
        response = RedirectResponse("/account", status_code=303)
        set_session_cookies(response, session)
        return response
    return templates.TemplateResponse(request, "login.html", {"error": error, "email": email}, status_code=400)


@app.get("/account")
def account(request: Request, user: CurrentUser) -> Response:
    return templates.TemplateResponse(request, "account.html", {"email": user.email})


@app.get("/account/delete")
def delete_account_page(request: Request, user: CurrentUser) -> Response:
    return templates.TemplateResponse(request, "delete_account.html", {"email": user.email})


@app.post("/account/delete")
def delete_account(request: Request, user: CurrentUser, password: Annotated[str, Form()]) -> Response:
    try:
        auth.sign_in(user.email, password)
        auth.delete_user(user.id)
    except auth.AuthRejected:
        error = "That password isn't correct. Nothing was deleted."
    except auth.AuthUnavailable:
        error = "We couldn't delete your account just now. Nothing was deleted, so please try again."
    else:
        response = templates.TemplateResponse(request, "account_deleted.html")
        clear_session_cookies(response)
        return response
    return templates.TemplateResponse(
        request, "delete_account.html", {"email": user.email, "error": error}, status_code=400
    )


def upload_page(request: Request, status_code: int = 200, **context) -> Response:
    context["max_file_bytes"] = uploads.MAX_FILE_BYTES
    context["document_types"] = document_reader.DOCUMENT_TYPES
    return templates.TemplateResponse(request, "upload.html", context, status_code=status_code)


@app.get("/documents/upload")
def upload_form(request: Request, user: CurrentUser) -> Response:
    return upload_page(request)


@app.post("/documents/upload")
async def upload_document(request: Request, user: CurrentUser) -> Response:
    # Checked first, so an oversized request is refused before it's read into memory.
    length = request.headers.get("content-length", "")
    if not length.isdigit():
        return upload_page(request, 411, error=uploads.UNREADABLE_MESSAGE)
    if int(length) > uploads.MAX_REQUEST_BYTES:
        return upload_page(request, 413, error=uploads.TOO_LARGE_MESSAGE)

    try:
        async with request.form(max_files=1, max_fields=1, max_part_size=uploads.MAX_REQUEST_BYTES) as form:
            file = form.get("document")
            if not isinstance(file, UploadFile):
                return upload_page(request, 400, error="Please choose a file to upload.")
            content = await file.read()
            chosen_type = form.get("document_type")
    except HTTPException:
        return upload_page(request, 400, error=uploads.UNREADABLE_MESSAGE)

    try:
        document = await run_in_threadpool(uploads.check_upload, content)
    except uploads.UploadRejected as rejected:
        return upload_page(request, 400, error=rejected.message)

    chosen = chosen_type in document_reader.DOCUMENT_TYPES
    document_type = chosen_type if chosen else await run_in_threadpool(document_reader.detect_type, document)
    if document_type is None:
        return upload_page(request, accepted=True, page_count=document.page_count)

    read_failed = False
    try:
        values = await run_in_threadpool(document_reader.extract_fields, document, document_type)
    except ai.AIUnavailable:
        read_failed = True
        values = {}
    current = await run_in_threadpool(profile.current_fields, user.id, document_type)
    return review_page(
        request, document_type, values, current,
        page_count=document.page_count, chosen=chosen, read_failed=read_failed,
    )


def review_page(
    request: Request, document_type: str, values: dict, current: dict, status_code: int = 200, **context
) -> Response:
    fields = []
    for key, value_type in allowed_fields(document_type).items():
        # A known type is already settled, and is kept with each saved field as its source.
        if key == "document_type" and document_type != document_reader.OTHER:
            continue
        value = values.get(key)
        fields.append({
            "key": key,
            "label": field_label(key),
            "input_type": "date" if value_type is ValueType.DATE else "text",
            "value": value,
            # Shown only for a real difference, so the user knows what saving would replace.
            "current": current[key] if key in current and value and current[key] != value else None,
        })
    return templates.TemplateResponse(
        request, "review.html", {"document_type": document_type, "fields": fields, **context}, status_code=status_code
    )


@app.post("/documents/confirm")
async def confirm_document(request: Request, user: CurrentUser) -> Response:
    form = await request.form()
    document_type = form.get("document_type")
    if document_type not in document_reader.DOCUMENT_TYPES:
        return RedirectResponse("/documents/upload", status_code=303)

    # Only approved fields are looked at, so anything else in the form is ignored.
    submitted, confirmed, errors = {}, {}, []
    for key, value_type in allowed_fields(document_type).items():
        if key == "document_type" and document_type != document_reader.OTHER:
            continue
        value = form.get(f"field_{key}")
        value = value.strip() if isinstance(value, str) else ""
        submitted[key] = value
        if not value:
            continue
        cleaned = document_reader.clean_value(value, value_type)
        if cleaned is None:
            errors.append(f"{field_label(key)}: enter a valid value. ID numbers can't be saved here.")
        else:
            confirmed[key] = cleaned
    editing = form.get("editing") == "1"
    current = await run_in_threadpool(profile.current_fields, user.id, document_type)
    # A blank box only removes a value when editing. On a new upload, it just means not found.
    cleared = tuple(key for key in current if editing and key in submitted and not submitted[key])
    if not confirmed and not cleared and not errors:
        errors.append("Please fill in at least one field, or cancel.")
    if errors:
        return review_page(
            request, document_type, submitted, {} if editing else current,
            status_code=400, errors=errors, editing=editing,
        )

    if cleared:
        await run_in_threadpool(profile.save_confirmed, user.id, document_type, confirmed, cleared)
    else:
        await run_in_threadpool(profile.save_confirmed, user.id, document_type, confirmed)
    return RedirectResponse("/profile?saved=1", status_code=303)


@app.get("/profile/edit")
def edit_profile(request: Request, user: CurrentUser, document_type: str = "") -> Response:
    if document_type not in document_reader.DOCUMENT_TYPES:
        return RedirectResponse("/profile", status_code=303)
    values = profile.current_fields(user.id, document_type)
    return review_page(request, document_type, values, {}, editing=True)


@app.get("/profile/remove")
def remove_document_page(request: Request, user: CurrentUser, document_type: str = "") -> Response:
    if document_type not in document_reader.DOCUMENT_TYPES:
        return RedirectResponse("/profile", status_code=303)
    count = len(profile.current_fields(user.id, document_type))
    return templates.TemplateResponse(request, "remove_document.html", {"document_type": document_type, "count": count})


@app.post("/profile/remove")
async def remove_document(request: Request, user: CurrentUser) -> Response:
    form = await request.form()
    document_type = form.get("document_type")
    if document_type not in document_reader.DOCUMENT_TYPES:
        return RedirectResponse("/profile", status_code=303)
    await run_in_threadpool(profile.delete_document, user.id, document_type)
    return RedirectResponse(f"/profile?removed={quote(document_type)}", status_code=303)


@app.get("/profile")
def view_profile(request: Request, user: CurrentUser, saved: bool = False, removed: str = "") -> Response:
    rows = profile.saved_rows(user.id)
    differing = profile.differing_keys(rows)
    fields = [
        {
            "label": field_label(key, with_document=True),
            "value": value,
            # Shared fields, like status, need their source to make sense.
            "source": source if not key.startswith(field_prefixes) else None,
            "differs": key in differing,
        }
        for key, value, source in rows
    ]
    sources = sorted({source for _, _, source in rows if source in document_reader.DOCUMENT_TYPES})
    removed = removed if removed in document_reader.DOCUMENT_TYPES else ""
    return templates.TemplateResponse(
        request, "profile.html", {"fields": fields, "sources": sources, "saved": saved, "removed": removed}
    )


@app.get("/ask")
def ask_page(request: Request, user: CurrentUser) -> Response:
    return templates.TemplateResponse(request, "ask.html", {"history": []})


@app.post("/ask")
async def ask(request: Request, user: CurrentUser) -> Response:
    form = await request.form()
    question = str(form.get("question") or "").strip()[: answers.MAX_QUESTION_CHARACTERS]
    # Kept only in the page, so no conversation is stored anywhere.
    history = [str(item)[: answers.MAX_QUESTION_CHARACTERS] for item in form.getlist("history")][-2:]
    if not question:
        return templates.TemplateResponse(request, "ask.html", {"history": history}, status_code=400)
    rows = await run_in_threadpool(profile.saved_rows, user.id)
    jobs = await run_in_threadpool(profile.job_periods, user.id)
    # Q&A gets the tracker's dates, so the two never disagree (T1.13).
    tracker = deadlines.track(rows, person_today(request), [(start, end) for _, start, end in jobs])
    rows = [*rows, *deadlines.as_profile_rows(tracker)]
    result = await run_in_threadpool(answers.answer, user.id, question, rows, history, person_today(request))
    return templates.TemplateResponse(
        request, "ask.html", {"question": question, "result": result, "history": [*history, question][-2:]}
    )


@app.get("/rumors")
def rumors_page(request: Request, user: CurrentUser) -> Response:
    return templates.TemplateResponse(request, "rumors.html", {"max_characters": rumors.MAX_TEXT_CHARACTERS})


@app.post("/rumors")
async def check_rumor(request: Request, user: CurrentUser) -> Response:
    form = await request.form()
    # Not stored or logged: a forward can hold other people's names and numbers.
    text = str(form.get("text") or "").strip()[: rumors.MAX_TEXT_CHARACTERS]
    context = {"max_characters": rumors.MAX_TEXT_CHARACTERS}
    if not text:
        return templates.TemplateResponse(request, "rumors.html", context, status_code=400)
    rows = await run_in_threadpool(profile.saved_rows, user.id)
    result = await run_in_threadpool(rumors.check, user.id, text, rows, person_today(request))
    return templates.TemplateResponse(request, "rumors.html", {**context, "result": result})


def person_today(request: Request) -> date:
    return dates.today_in(dates.time_zone(request.cookies.get(TIME_ZONE_COOKIE)))


@app.get("/tracker")
def tracker_page(request: Request, user: CurrentUser, reminders_saved: bool = False) -> Response:
    rows = profile.saved_rows(user.id)
    jobs = profile.job_periods(user.id)
    today = person_today(request)
    tracker = deadlines.track(rows, today, [(start, end) for _, start, end in jobs])
    # Deadlines assume their rule is in effect, so the shared tracker's stage is shown wherever it isn't.
    rules = rule_tracker.load(user.id)
    # Approved official changes behind a deadline's rule or section are noted beside it (A1.11).
    changes = alerts.approved_changes(user.id)
    return templates.TemplateResponse(
        request,
        "tracker.html",
        {
            "tracker": tracker,
            "rule_warnings": lambda source: rule_tracker.warnings(rules, [source.citation, source.rule], today),
            "rule_updates": alerts.deadline_updates(changes, rules, today),
            "today": today,
            "readable": dates.readable,
            "has_profile": bool(rows),
            "reminders_on": profile.reminders_enabled(user.id),
            "reminder_days": reminders.REMINDER_DAYS,
            "reminders_saved": reminders_saved,
        },
    )


@app.post("/tracker/reminders")
async def save_reminders(request: Request, user: CurrentUser) -> Response:
    form = await request.form()
    enabled = form.get("enabled") == "yes"
    # Stored so the daily run counts days from the person's own date.
    zone = dates.time_zone(request.cookies.get(TIME_ZONE_COOKIE)).key
    await run_in_threadpool(profile.set_reminders, user.id, enabled, zone)
    return RedirectResponse("/tracker?reminders_saved=1", status_code=303)


def travel_page(
    request: Request, user_id: str, trip: travel.Trip | None = None, answers_given: travel.Answers | None = None,
    errors: list[str] = (), status_code: int = 200, plan_id: str = "", saved: bool = False,
) -> Response:
    """The travel planner (Feature 4): the form, saved trips, and a plan when a trip is given."""
    today = person_today(request)
    context = {
        "saved_plans": travel.saved_plans(user_id), "trip": trip, "answers": answers_given or travel.Answers(),
        "errors": list(errors), "plan_id": plan_id, "saved": saved, "readable": dates.readable, "today": today,
        "wait_times_url": travel.wait_times_url(), "travel_page_url": travel.travel_page_url(),
        "restrictions": travel.travel_restrictions(), "plan": None,
    }
    if trip and not errors:
        rows = profile.saved_rows(user_id)
        jobs = profile.job_periods(user_id)
        plan = travel.plan_trip(rows, trip, answers_given or travel.Answers(), today, [(s, e) for _, s, e in jobs])
        rules = rule_tracker.load(user_id)
        # A saved plan is worked out again each time, with approved changes noted beside the steps they touch (V1.9).
        context.update({
            "plan": plan, "has_profile": bool(rows),
            "rule_warnings": lambda source: rule_tracker.warnings(rules, [source.citation, source.rule], today) if source else [],
            "rule_updates": alerts.deadline_updates(alerts.approved_changes(user_id), rules, today),
        })
    return templates.TemplateResponse(request, "travel.html", context, status_code=status_code)


def _trip_from_form(form, errors: list[str]) -> tuple[travel.Trip | None, travel.Answers]:
    leave = _form_date(form, "leave_on", "The leave date", errors)
    back = _form_date(form, "return_on", "The return date", errors)
    if not errors and (leave is None or back is None):
        errors.append("Enter both the leave date and the return date.")
    answers_given = travel.Answers(
        pending_i485=form.get("pending_i485") == "yes",
        advance_parole=form.get("advance_parole") == "yes",
        risk_history=form.get("risk_history") == "yes",
    )
    if errors:
        return None, answers_given
    trip = travel.Trip(leave, back, str(form.get("destination") or "").strip(), str(form.get("return_port") or "").strip())
    return trip, answers_given


@app.get("/travel")
def travel_planner(request: Request, user: CurrentUser, plan: str = "", saved: bool = False) -> Response:
    trip = None
    if plan:
        trip = next((t for plan_id, t in travel.saved_plans(user.id) if plan_id == plan), None)
        if trip is None:
            return travel_page(request, user.id, errors=["That saved trip wasn't found."], status_code=404)
    return travel_page(request, user.id, trip, plan_id=plan if trip else "", saved=saved)


@app.post("/travel")
async def plan_travel(request: Request, user: CurrentUser) -> Response:
    form = await request.form()
    errors: list[str] = []
    trip, answers_given = _trip_from_form(form, errors)
    if trip:
        errors += travel.check_trip(trip, person_today(request))
    if errors:
        return await run_in_threadpool(travel_page, request, user.id, None, answers_given, errors, 400)
    if form.get("action") == "save":
        plan_id = await run_in_threadpool(travel.save_plan, user.id, trip)
        return RedirectResponse(f"/travel?plan={plan_id}&saved=1", status_code=303)
    return await run_in_threadpool(travel_page, request, user.id, trip, answers_given)


@app.post("/travel/delete")
async def delete_travel_plan(request: Request, user: CurrentUser) -> Response:
    form = await request.form()
    try:
        plan_id = str(uuid.UUID(str(form.get("id") or "")))
    except ValueError:
        return travel_page(request, user.id, errors=["That saved trip wasn't found."], status_code=400)
    await run_in_threadpool(travel.delete_plan, user.id, plan_id)
    return RedirectResponse("/travel", status_code=303)


@app.get("/alerts")
def alerts_page(request: Request, user: CurrentUser, show: str = "", saved: bool = False) -> Response:
    """Approved official changes that name a status in the person's documents, or all of them (A1.10)."""
    statuses = deadlines.statuses_in(profile.saved_rows(user.id))
    with user_transaction(user.id) as connection:
        choice = alerts.settings_of(connection)
        show_all = show == "all" or choice.all_changes
        changes = alerts.history(connection, statuses, show_all)
    return templates.TemplateResponse(
        request,
        "alerts.html",
        {
            "changes": changes, "statuses": statuses, "show_all": show_all, "choice": choice, "saved": saved,
            "readable": dates.readable, "stage_labels": rule_tracker.STAGE_LABELS,
        },
    )


@app.post("/alerts/settings")
async def save_alert_settings(request: Request, user: CurrentUser) -> Response:
    form = await request.form()
    await run_in_threadpool(alerts.save_settings, user.id, form.get("all_changes") == "yes", form.get("email") == "yes")
    return RedirectResponse("/alerts?saved=1", status_code=303)


@app.get("/tasks/send-alerts")
def send_alert_emails(request: Request) -> Response:
    """Started once a day by the scheduler, after the watch run."""
    if not from_scheduler(request):
        return PlainTextResponse("Not found", status_code=404)
    summary = alerts.send_emails()
    return PlainTextResponse(f"{summary.people} people, {summary.emails_sent} sent, {summary.not_sent} not sent, {len(summary.errors)} errors")


@app.get("/tasks/send-reminders")
def send_reminders(request: Request) -> Response:
    """Started once a day by the scheduler, which sends the shared secret."""
    if not from_scheduler(request):
        return PlainTextResponse("Not found", status_code=404)
    summary = reminders.run()
    return PlainTextResponse(f"{summary.people} people, {summary.emails_sent} sent, {summary.not_sent} not sent, {len(summary.errors)} errors")


def from_scheduler(request: Request) -> bool:
    """The scheduler sends the shared secret. Unset means these runs can't be started over the web."""
    expected = settings.cron_secret.get_secret_value() if settings.cron_secret else ""
    given = request.headers.get("authorization", "")
    return bool(expected) and secrets.compare_digest(given.encode(), f"Bearer {expected}".encode())


@app.get("/tasks/watch")
def watch_sources(request: Request) -> Response:
    """The daily Federal Register watch run (A1.1)."""
    if not from_scheduler(request):
        return PlainTextResponse("Not found", status_code=404)
    summary = watch.run()
    # Explanations come after the run is recorded, so a model outage never fails the watcher (A1.8).
    explained = alerts.explain_pending() if summary.ok else 0
    status = "ok" if summary.ok else f"failed: {summary.error_type}"
    return PlainTextResponse(f"{status}, {summary.documents} documents, {summary.changes_saved} new changes, "
                             f"{explained} explained",
                             status_code=200 if summary.ok else 500)


@app.get("/tasks/watcher-health")
def check_watchers(request: Request) -> Response:
    """Scheduled apart from the watch run, so a watcher that stops running still raises an alarm (A1.12)."""
    if not from_scheduler(request):
        return PlainTextResponse("Not found", status_code=404)
    found = watch.health()
    if found:
        watch.alarm(found)
    return PlainTextResponse("ok" if not found else "; ".join(found), status_code=200 if not found else 503)


@app.get("/health/watchers")
def watchers_health() -> Response:
    """For an outside uptime monitor, in case the scheduler itself stops. Shows only watcher names and
    error types."""
    found = watch.health()
    return PlainTextResponse("ok" if not found else "; ".join(found), status_code=200 if not found else 503)


def tracker_details_page(request: Request, user_id: str, errors: list[str] = (), status_code: int = 200, saved: bool = False) -> Response:
    entered = profile.current_fields(user_id, ENTERED_SOURCE)
    return templates.TemplateResponse(
        request,
        "tracker_details.html",
        {
            "entered": entered,
            "jobs": profile.job_periods(user_id),
            "cap_statuses": CAP_STATUSES,
            "labels": {key: label for key, (label, _) in ENTERED_FIELDS.items()},
            "readable": dates.readable,
            "errors": errors,
            "saved": saved,
        },
        status_code=status_code,
    )


@app.get("/tracker/details")
def tracker_details(request: Request, user: CurrentUser, saved: bool = False) -> Response:
    return tracker_details_page(request, user.id, saved=saved)


def _form_date(form, name: str, label: str, errors: list[str]) -> date | None:
    value = str(form.get(name) or "").strip()
    if not value:
        return None
    parsed = dates.parse_date(value)
    if parsed is None:
        errors.append(f"{label} must be a date.")
    return parsed


@app.post("/tracker/details")
async def save_tracker_details(request: Request, user: CurrentUser) -> Response:
    form = await request.form()
    errors: list[str] = []
    values: dict[str, str] = {}
    for key in ("entered_opt_first_start", "entered_last_work_day"):
        parsed = _form_date(form, key, ENTERED_FIELDS[key][0], errors)
        if parsed:
            values[key] = parsed.isoformat()
    year = str(form.get("entered_cap_fiscal_year") or "").strip()
    status = str(form.get("entered_cap_status") or "").strip()
    if year:
        if not (year.isdigit() and 2000 <= int(year) <= 2100):
            errors.append("The fiscal year must be a year, like 2027.")
        elif status not in CAP_STATUSES:
            errors.append("Choose your petition's status.")
        else:
            values["entered_cap_fiscal_year"], values["entered_cap_status"] = year, status
    if form.get("entered_no_jobs") == "yes":
        values["entered_no_jobs"] = "yes"
    if errors:
        return tracker_details_page(request, user.id, errors, status_code=400)
    cleared = tuple(key for key in ENTERED_FIELDS if key not in values)
    await run_in_threadpool(profile.save_confirmed, user.id, ENTERED_SOURCE, values, cleared)
    return RedirectResponse("/tracker/details?saved=1", status_code=303)


@app.post("/tracker/jobs")
async def add_job(request: Request, user: CurrentUser) -> Response:
    form = await request.form()
    errors: list[str] = []
    start = _form_date(form, "start_date", "The start date", errors)
    end = _form_date(form, "end_date", "The end date", errors)
    if start is None and not errors:
        errors.append("Enter the job's start date.")
    if start and end and end < start:
        errors.append("The end date can't be before the start date.")
    if errors:
        return tracker_details_page(request, user.id, errors, status_code=400)
    await run_in_threadpool(profile.add_job_period, user.id, start, end)
    return RedirectResponse("/tracker/details?saved=1", status_code=303)


@app.post("/tracker/jobs/delete")
async def delete_job(request: Request, user: CurrentUser) -> Response:
    form = await request.form()
    try:
        period_id = str(uuid.UUID(str(form.get("id") or "")))
    except ValueError:
        return tracker_details_page(request, user.id, ["That job wasn't found."], status_code=400)
    await run_in_threadpool(profile.delete_job_period, user.id, period_id)
    return RedirectResponse("/tracker/details?saved=1", status_code=303)


@app.post("/logout")
def logout(request: Request) -> Response:
    access_token = request.cookies.get(ACCESS_COOKIE)
    if access_token:
        try:
            auth.sign_out(access_token)
        except auth.AuthUnavailable:
            pass
    response = RedirectResponse("/login", status_code=303)
    clear_session_cookies(response)
    return response
