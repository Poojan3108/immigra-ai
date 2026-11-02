import logging
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartParser

from app import ai, auth, document_reader, profile, uploads
from app.config import settings
from app.document_fields import ValueType, allowed_fields, field_label, field_prefixes
from app.logging_config import configure_logging

configure_logging()
# By default larger uploads spill into a temp file. Raw documents must stay in memory only.
MultiPartParser.spool_max_size = uploads.MAX_REQUEST_BYTES
logger = logging.getLogger(__name__)

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"
REFRESH_COOKIE_MAX_AGE = 60 * 60 * 24 * 30
MIN_PASSWORD_LENGTH = 12

UNAVAILABLE_MESSAGE = "We couldn't reach the login service. Please try again in a few minutes."

app = FastAPI(title="Visa Assistant")
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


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


@app.get("/profile")
def view_profile(request: Request, user: CurrentUser, saved: bool = False) -> Response:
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
    return templates.TemplateResponse(request, "profile.html", {"fields": fields, "sources": sources, "saved": saved})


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
