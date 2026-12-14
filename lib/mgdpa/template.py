from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

DEFAULT_TEMPLATE_PATH = (
    Path(__file__).resolve().parents[2]
    / "docs"
    / "research"
    / "templates"
    / "mgdpa-transaction-request.md"
)

DEFAULT_DATE_RANGE_START = "January 1, 2025"


@dataclass(frozen=True)
class RequestContext:
    county_name: str
    requester_name: str
    requester_email: str
    requester_phone: str = ""
    request_date: str = ""
    date_range_start: str = DEFAULT_DATE_RANGE_START
    anonymous: bool = False


def load_template(path: Path | None = None) -> str:
    template_path = path or DEFAULT_TEMPLATE_PATH
    return template_path.read_text(encoding="utf-8")


def render_request_body(
    template: str,
    ctx: RequestContext,
) -> str:
    body = template
    body = body.replace("[County Name]", ctx.county_name)
    body = body.replace("[Your name or organization]", ctx.requester_name)
    body = body.replace("[YYYY-MM-DD]", ctx.request_date)
    body = body.replace("[your email]", ctx.requester_email)

    contact_line = f"{ctx.requester_name} · {ctx.requester_email}"
    if ctx.requester_phone:
        contact_line += f" · {ctx.requester_phone}"
    body = body.replace("[Name] · [Email] · [Phone]", contact_line)
    body = body.replace("[Name]", ctx.requester_name)
    body = body.replace("[Email]", ctx.requester_email)
    body = body.replace("[Phone]", ctx.requester_phone or "—")

    if ctx.anonymous:
        anonymous_note = (
            "I am submitting this request anonymously. Under MGDPA, I am not required "
            "to provide my name or the reason for this request.\n\n"
        )
        marker = "This is a formal request for access to government data"
        if marker in body:
            body = body.replace(marker, anonymous_note + marker, 1)

    return body


def render_email(
    template: str,
    ctx: RequestContext,
) -> tuple[str, str]:
    subject = f"MGDPA request — {ctx.county_name} financial transaction data"
    body = render_request_body(template, ctx)
    return subject, body
