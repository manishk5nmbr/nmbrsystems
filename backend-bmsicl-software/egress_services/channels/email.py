import os
import smtplib
from email.header import Header
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr

from django.conf import settings
def send_email(**kwargs):
    """
    Refer https://gist.github.com/frankyxhl/981055b2f1f1698f873dc8e1956d43db
    Function to send emails with optional CSV attachments.
    """
    status = MsgStatus.DO_NOT_SEND_IN_DEV.value
    log_msg = None

    notif_config = kwargs.get("notif_config")
    receiver_addr = kwargs.get("receiver_addr")
    mail_content = kwargs.get("final_message")
    csv_file_path = kwargs.get("csv_file_path", None)
    MAIL_CONFIG = kwargs.get("mail_config")
    if MAIL_CONFIG is None:  # for all other email notifications
        MAIL_CONFIG = WhitelabelService.get_whitelabel_mail_config(None, None)
    # log.info(f"MAIL_CONFIG - {MAIL_CONFIG}")  # - never publish keys in log

    if settings.ACTIVE_ENVIRONMENT != ENVIRONMENTS.DEV:
        if receiver_addr not in CustomExceptions.NULL_VARS:
            msg = MIMEMultipart()
            msg["Subject"] = Header(notif_config[EMA.subject], "utf-8")
            msg["From"] = formataddr(
                (
                    str(Header(MAIL_CONFIG["app_title"], "utf-8")),
                    MAIL_CONFIG["from"],
                )
            )
            msg["To"] = receiver_addr

            msg.attach(MIMEText(mail_content, "html", "utf-8"))

            # Conditionally attach the CSV file if it exists
            if csv_file_path and os.path.exists(csv_file_path):
                with open(csv_file_path, "rb") as f:
                    part = MIMEApplication(
                        f.read(), Name=os.path.basename(csv_file_path)
                    )
                    part[
                        "Content-Disposition"
                    ] = f'attachment; filename="{os.path.basename(csv_file_path)}"'
                    msg.attach(part)
                log.info(f"CSV file {csv_file_path} attached to the email.")

            log.info(f"Opening email connection for {notif_config['id']}")

            # if MAIL_CONFIG["service"] == "zoho":
            #     server = smtplib.SMTP_SSL(MAIL_CONFIG["host"], MAIL_CONFIG["port"])
            #     server.login(MAIL_CONFIG["username"], MAIL_CONFIG["password"])
            if MAIL_CONFIG["service"] in ["zoho", "sendgrid"]:
                server = smtplib.SMTP_SSL(MAIL_CONFIG["host"], MAIL_CONFIG["port"])
                server.login(MAIL_CONFIG["username"], MAIL_CONFIG["password"])
            elif MAIL_CONFIG["service"] == "ses":
                server = smtplib.SMTP(MAIL_CONFIG["host"], MAIL_CONFIG["port"])
                server.starttls()
                server.login(MAIL_CONFIG["username"], MAIL_CONFIG["password"])
            else:
                raise RuntimeError("Incorrect mail configuration")

            send_errors = server.sendmail(
                MAIL_CONFIG["from"], [receiver_addr], msg.as_string()
            )
            server.quit()

            if len(send_errors.keys()) == 0:
                log.info(
                    f"Email sent - {receiver_addr}, for Notification - {notif_config['id']}"
                )
                status = MsgStatus.SENT.value
            else:
                log.fatal("error sending email", send_errors)
                status = MsgStatus.SEND_FAIL.value
                log_msg = send_errors
        else:
            status = MsgStatus.SEND_FAIL.value
            log.fatal("Empty receiver_addr address.")
    else:
        log.warning("NOT SENT in dev env or receiver_addr might be empty.")

    return status, log_msg
