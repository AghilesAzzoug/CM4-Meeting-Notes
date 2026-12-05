import logging
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import markdown
from tenacity import retry, stop_after_attempt, wait_exponential

log = logging.getLogger("meeting-recorder")

_SMTP_PORT = 465
_SMTP_HOST = "smtp.gmail.com"


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=2, min=2, max=30))
def send_email(
    subject: str,
    markdown_body: str,
    recipients: list[str],
) -> None:
    html_body = markdown.markdown(markdown_body)

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = os.environ["GMAIL_SENDER"]
    msg["To"] = ", ".join(recipients)

    msg.attach(MIMEText(markdown_body, "plain"))
    msg.attach(MIMEText(html_body, "html"))

    log.info("Connecting to %s:%d", _SMTP_HOST, _SMTP_PORT)
    with smtplib.SMTP_SSL(_SMTP_HOST, _SMTP_PORT) as smtp_server:
        smtp_server.login(os.environ["GMAIL_SENDER"], os.environ["GMAIL_TOKEN"])
        smtp_server.sendmail(os.environ["GMAIL_SENDER"], recipients, msg.as_string())

    log.info("Email sent to %s", recipients)
