import smtplib
from email.message import EmailMessage
from flask import current_app


def send_email(to_address, subject, body):
    """Send a plain-text e-mail. Returns True if sent.

    If SMTP is not configured (no MAIL_SERVER), the message is printed to the
    terminal instead so the flow can still be tested during development.
    """
    cfg = current_app.config
    if not cfg["MAIL_SERVER"]:
        print("\n" + "=" * 70)
        print("[DEV MODE - MAIL_SERVER not set] E-mail NOT sent. Content below:")
        print(f"To: {to_address}\nSubject: {subject}\n\n{body}")
        print("=" * 70 + "\n")
        return False

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg["MAIL_FROM"]
    msg["To"] = to_address
    msg.set_content(body)
    try:
        with smtplib.SMTP(cfg["MAIL_SERVER"], cfg["MAIL_PORT"], timeout=15) as smtp:
            if cfg["MAIL_USE_TLS"]:
                smtp.starttls()
            if cfg["MAIL_USERNAME"]:
                smtp.login(cfg["MAIL_USERNAME"], cfg["MAIL_PASSWORD"])
            smtp.send_message(msg)
        return True
    except Exception as exc:  # network/auth problems must not crash the page
        current_app.logger.error("Could not send e-mail: %s", exc)
        return False
