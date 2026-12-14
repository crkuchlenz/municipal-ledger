from __future__ import annotations

import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage


@dataclass(frozen=True)
class SmtpConfig:
    host: str
    port: int
    username: str
    password: str
    from_email: str
    from_name: str
    reply_to: str
    use_ssl: bool
    bcc_email: str | None = None

    @classmethod
    def from_env(cls) -> SmtpConfig:
        host = os.getenv("MGDPA_SMTP_HOST", "mail.privateemail.com")
        port = int(os.getenv("MGDPA_SMTP_PORT", "465"))
        username = os.getenv("MGDPA_SMTP_USERNAME", "")
        password = os.getenv("MGDPA_SMTP_PASSWORD", "")
        from_email = os.getenv("MGDPA_SMTP_FROM", username)
        from_name = os.getenv("MGDPA_SMTP_FROM_NAME", os.getenv("MGDPA_REQUESTER_NAME", ""))
        reply_to = os.getenv("MGDPA_REQUESTER_EMAIL", from_email)
        use_ssl = os.getenv("MGDPA_SMTP_USE_SSL", "true").lower() in {"1", "true", "yes"}
        # Default BCC to the authenticated mailbox so sends are verifiable in Sent/BCC.
        bcc_email = os.getenv("MGDPA_BCC_EMAIL") or username or None

        missing = [
            name
            for name, value in (
                ("MGDPA_SMTP_USERNAME", username),
                ("MGDPA_SMTP_PASSWORD", password),
                ("MGDPA_SMTP_FROM or MGDPA_SMTP_USERNAME", from_email),
            )
            if not value
        ]
        if missing:
            raise ValueError(
                "Missing SMTP configuration: "
                + ", ".join(missing)
                + ". Set credentials in .env before using --send.",
            )

        return cls(
            host=host,
            port=port,
            username=username,
            password=password,
            from_email=from_email,
            from_name=from_name,
            reply_to=reply_to,
            use_ssl=use_ssl,
            bcc_email=bcc_email,
        )


def build_message(
    *,
    to_email: str,
    subject: str,
    body: str,
    config: SmtpConfig,
    anonymous: bool = False,
) -> EmailMessage:
    message = EmailMessage()
    if anonymous or not config.from_name:
        message["From"] = config.from_email
    else:
        message["From"] = f"{config.from_name} <{config.from_email}>"
    message["To"] = to_email
    message["Subject"] = subject
    message["Reply-To"] = config.reply_to
    message.set_content(body)
    return message


def send_message(message: EmailMessage, config: SmtpConfig) -> None:
    recipients = [message["To"]]
    if config.bcc_email:
        recipients.append(config.bcc_email)

    context = ssl.create_default_context()
    if config.use_ssl:
        with smtplib.SMTP_SSL(config.host, config.port, context=context) as client:
            client.login(config.username, config.password)
            client.send_message(message, to_addrs=recipients)
        return

    with smtplib.SMTP(config.host, config.port) as client:
        client.starttls(context=context)
        client.login(config.username, config.password)
        client.send_message(message, to_addrs=recipients)
