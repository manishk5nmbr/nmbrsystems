import os

from celery import shared_task
from slack_sdk import WebClient

from BMSICL.constants import ENVIRONMENTS
from BMSICL.settings import ACTIVE_ENVIRONMENT, SLACK_TOKEN
from utility.exception_handler import RuntimeErrorInternalOnly
from egress_services.apps import log
from egress_services.egress_services import InternalNotification, send_emails_to_devs
from egress_services.egress_services.googlesheets import send_to_gsheets

client = WebClient(token=SLACK_TOKEN)


def notify_on_slack(channel, data, event_type=None, account_type=None):
    if channel == InternalNotification.Channels.SALES:
        send_to_gsheets.delay(
            channel=channel, data=data, event_type=event_type, account_type=account_type
        )

    send_slack.delay(
        channel=channel, data=data, event_type=event_type, account_type=account_type
    )
    return


@shared_task(name="egress_services.send_slack")
def send_slack(**kwargs):
    if ACTIVE_ENVIRONMENT != ENVIRONMENTS.DEV:
        try:
            if kwargs["channel"] == InternalNotification.Channels.SALES:
                msg = f"{ACTIVE_ENVIRONMENT} | {kwargs.get('event_type', 'EventType N/A')} | {str(kwargs.get('account_type', 'AccountType N/A'))} | {str(kwargs.get('data', ''))}"
            else:
                msg = f"{ACTIVE_ENVIRONMENT} - {str(kwargs['data'])}"

            response = client.chat_postMessage(channel=kwargs["channel"], text=msg)
            log.info(f"Slack: {response['message']['text']}")
        except Exception as e:
            log.fatal(f"Slack message sending failed - {e}")
            send_emails_to_devs(
                f"Slack message sending failed - {e} and original message - {str(kwargs['data'])}"
            )

    return


def send_zip_to_slack(channel, msg, zip_path):
    try:
        file_response = client.files_upload_v2(
            title="Invoices", file=zip_path, initial_comment=msg
        )
        file_permalink = file_response["file"]["permalink"]
        msg_with_link = (
            f"{ACTIVE_ENVIRONMENT} | {msg}" f"\n<{file_permalink}|View the file>"
        )
        response = client.chat_postMessage(channel=channel, text=msg_with_link)
        log.info(f"Slack: {response['message']['text']}")
    except Exception as e:
        RuntimeErrorInternalOnly(str(e))
