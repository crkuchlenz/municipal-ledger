from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lib.env import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env", override=True)

from lib.county_access.matrix_io import load_matrix  # noqa: E402
from lib.mgdpa.contacts import ContactResolver  # noqa: E402
from lib.mgdpa.manifest import load_manifest, save_manifest  # noqa: E402
from lib.mgdpa.send import send_manifest_rows  # noqa: E402
from lib.mgdpa.smtp import SmtpConfig  # noqa: E402
from lib.mgdpa.template import RequestContext, load_template, render_email  # noqa: E402

DEFAULT_MATRIX_PATH = ROOT / "docs" / "research" / "county_access_matrix.csv"
DEFAULT_OUTPUT_DIR = ROOT / "data" / "mgdpa_requests"
DEFAULT_MANIFEST_PATH = DEFAULT_OUTPUT_DIR / "manifest.csv"


def _resolve_project_path(path: Path) -> Path:
    if path.is_absolute():
        return path
    return (ROOT / path).resolve()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Generate MGDPA transaction request emails for all Minnesota counties. "
            "Outputs draft messages and a tracking manifest. Use --send to deliver via SMTP."
        ),
    )
    parser.add_argument(
        "--matrix-path",
        type=Path,
        default=Path(os.getenv("COUNTY_ACCESS_MATRIX_PATH", DEFAULT_MATRIX_PATH)),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(os.getenv("MGDPA_OUTPUT_DIR", DEFAULT_OUTPUT_DIR)),
    )
    parser.add_argument(
        "--manifest-path",
        type=Path,
        default=Path(os.getenv("MGDPA_MANIFEST_PATH", DEFAULT_MANIFEST_PATH)),
    )
    parser.add_argument(
        "--requester-name",
        default=os.getenv("MGDPA_REQUESTER_NAME", ""),
        help="Your name or organization (required unless set in env)",
    )
    parser.add_argument(
        "--requester-email",
        default=os.getenv("MGDPA_REQUESTER_EMAIL", ""),
        help="Reply-to email for county responses (required unless set in env)",
    )
    parser.add_argument(
        "--requester-phone",
        default=os.getenv("MGDPA_REQUESTER_PHONE", ""),
    )
    parser.add_argument(
        "--request-date",
        default=os.getenv("MGDPA_REQUEST_DATE", date.today().isoformat()),
    )
    parser.add_argument(
        "--county-key",
        action="append",
        dest="county_keys",
        help="Limit generation to one or more county keys",
    )
    parser.add_argument(
        "--skip-contact-scrape",
        action="store_true",
        help="Use only finance_contact values already in the matrix",
    )
    parser.add_argument(
        "--regenerate-all",
        action="store_true",
        help="Overwrite manifest rows even if already marked sent/responded/fulfilled",
    )
    parser.add_argument(
        "--request-delay",
        type=float,
        default=float(os.getenv("MGDPA_REQUEST_DELAY", "0.35")),
    )
    parser.add_argument(
        "--send",
        action="store_true",
        help="Send draft manifest rows via SMTP (default: dry-run unless --send is set)",
    )
    parser.add_argument(
        "--send-only",
        action="store_true",
        help="Skip draft regeneration; send from existing manifest only",
    )
    parser.add_argument(
        "--anonymous",
        action="store_true",
        default=os.getenv("MGDPA_ANONYMOUS", "").lower() in {"1", "true", "yes"},
        help="Omit sender display name; suitable for anonymous MGDPA requests",
    )
    parser.add_argument(
        "--send-delay",
        type=float,
        default=float(os.getenv("MGDPA_SEND_DELAY", "30")),
        help="Seconds between outbound emails when sending",
    )
    parser.add_argument(
        "--include-govqa-without-email",
        action="store_true",
        help="Attempt email even when GovQA portal exists but no recipient is resolved",
    )
    return parser.parse_args()


def _business_days_after(start: date, days: int) -> date:
    current = start
    added = 0
    while added < days:
        current += timedelta(days=1)
        if current.weekday() < 5:
            added += 1
    return current


def _should_preserve(existing: dict[str, str] | None, preserve_sent: bool) -> bool:
    if not existing or not preserve_sent:
        return False
    return existing.get("status", "") in {"sent", "responded", "fulfilled", "denied"}


def build_manifest_rows(args: argparse.Namespace) -> list[dict[str, str]]:
    requester_name = args.requester_name
    if args.anonymous:
        requester_name = os.getenv("MGDPA_ANONYMOUS_NAME", "Anonymous requester")

    if not args.requester_email:
        raise SystemExit(
            "Set --requester-email (or MGDPA_REQUESTER_EMAIL in .env) before generating requests.",
        )
    if not args.anonymous and not requester_name:
        raise SystemExit(
            "Set --requester-name (or MGDPA_REQUESTER_NAME in .env), or pass --anonymous.",
        )

    matrix = load_matrix(args.matrix_path)
    if not matrix:
        raise SystemExit(f"No counties found in matrix: {args.matrix_path}")

    selected_keys = args.county_keys or sorted(matrix)
    missing = [key for key in selected_keys if key not in matrix]
    if missing:
        raise SystemExit(f"Unknown county keys: {', '.join(missing)}")

    existing_manifest = load_manifest(args.manifest_path)
    template = load_template()
    ctx = RequestContext(
        county_name="",
        requester_name=requester_name,
        requester_email=args.requester_email,
        requester_phone="" if args.anonymous else args.requester_phone,
        request_date=args.request_date,
        anonymous=args.anonymous,
    )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    emails_dir = args.output_dir / "emails"
    emails_dir.mkdir(parents=True, exist_ok=True)

    resolver = ContactResolver(
        scrape=not args.skip_contact_scrape,
        request_delay_seconds=args.request_delay,
    )
    rows: list[dict[str, str]] = []

    try:
        for county_key in selected_keys:
            county = matrix[county_key]
            prior = existing_manifest.get(county_key)
            if prior is not None and _should_preserve(prior, preserve_sent=not args.regenerate_all):
                rows.append(prior)
                continue

            county_ctx = RequestContext(
                county_name=county["name"],
                requester_name=ctx.requester_name,
                requester_email=ctx.requester_email,
                requester_phone=ctx.requester_phone,
                request_date=ctx.request_date,
                anonymous=args.anonymous,
            )
            subject, body = render_email(template, county_ctx)
            contact = resolver.resolve(county)

            email_path = emails_dir / f"{county_key}.md"
            email_path.write_text(
                f"To: {contact.email or '[LOOKUP REQUIRED — see data_practices_url]'}\nSubject: {subject}\n\n{body}\n",
                encoding="utf-8",
            )

            request_date = date.fromisoformat(args.request_date)
            rows.append(
                {
                    "county_key": county_key,
                    "name": county["name"],
                    "website_url": county.get("website_url", ""),
                    "delivery_channel": contact.delivery_channel,
                    "recipient_email": contact.email or "",
                    "recipient_source": contact.source,
                    "govqa_url": county.get("govqa_url", ""),
                    "data_practices_url": county.get("data_practices_url", ""),
                    "request_subject": subject,
                    "request_file": str(email_path.relative_to(ROOT)),
                    "status": "draft",
                    "sent_date": "",
                    "response_due_date": _business_days_after(request_date, 10).isoformat(),
                    "notes": contact.notes,
                },
            )
    finally:
        resolver.close()

    if not args.regenerate_all:
        for county_key, prior in existing_manifest.items():
            if county_key not in {row["county_key"] for row in rows}:
                rows.append(prior)

    rows.sort(key=lambda row: row["county_key"])
    return rows


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    args = parse_args()
    args.output_dir = _resolve_project_path(args.output_dir)
    args.manifest_path = _resolve_project_path(args.manifest_path)
    args.matrix_path = _resolve_project_path(args.matrix_path)

    if args.send_only:
        manifest = load_manifest(args.manifest_path)
        if not manifest:
            raise SystemExit(f"No manifest rows found at {args.manifest_path}")
        rows = list(manifest.values())
        if args.county_keys:
            rows = [row for row in rows if row["county_key"] in args.county_keys]
    else:
        rows = build_manifest_rows(args)

    if args.send or args.send_only:
        config = SmtpConfig.from_env()
        send_log_path = _resolve_project_path(
            Path(os.getenv("MGDPA_SEND_LOG_PATH", args.output_dir / "send_log.csv")),
        )
        rows, stats = send_manifest_rows(
            rows,
            config=config,
            anonymous=args.anonymous,
            send_delay_seconds=args.send_delay,
            skip_govqa_without_email=not args.include_govqa_without_email,
            dry_run=not args.send,
            send_log_path=send_log_path,
        )
        save_manifest(args.manifest_path, rows)
        print(f"Send summary: {stats}")
        print(f"BCC audit copies: {config.bcc_email or '(none)'}")
        print(f"Send log: {send_log_path}")
        if not args.send:
            print("Dry run only. Re-run with --send to deliver messages.")
        return

    save_manifest(args.manifest_path, rows)

    resolved = sum(1 for row in rows if row.get("recipient_email"))
    govqa = sum(1 for row in rows if row.get("govqa_url"))
    drafts = sum(1 for row in rows if row.get("status") == "draft")

    print(f"Wrote {len(rows)} manifest rows to {args.manifest_path}")
    print(f"Draft requests: {drafts}")
    print(f"Recipient emails resolved: {resolved}/{len(rows)}")
    print(f"Counties with GovQA portal: {govqa}")
    print(f"Email drafts: {args.output_dir / 'emails'}")


if __name__ == "__main__":
    main()
