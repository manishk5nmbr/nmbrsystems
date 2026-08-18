import copy

from celery import shared_task

from authentication.models import User
from authentication.utils import verify_email, verify_phone
from BMSICL.constants import APIType, CustomExceptions, MsgStatus, MsgTypes
from BMSICL.settings import BASE_DIR, EMAIL_ADMINS
from utility.apps import log
from utility.exception_handler import RuntimeErrorInternalOnly, RuntimeErrorToBoth
from egress_services.egress_services.dispatchers import EMA, WHA, InternalNotification
from egress_services.egress_services.email import send_email
from egress_services.egress_services.messages.service import MessageService
from egress_services.egress_services.notifications.models_notifs import Notifications


def get_tabular_format():
    tabular_format = {}
    data = copy.deepcopy(Notifications.CONFIG_LIST)
    for command, details in data.items():
        if "delivery_services" in details:
            details["delivery_services"] = [
                Notifications.Egress.get_variable_name(func)
                for func in details["delivery_services"]
            ]

        tabular_format[command] = details
    return tabular_format


def is_valid(notif_config, variables: dict):
    """
    Checks if a notification template is called correctly or not.
    """
    if (
        notif_config.get("parameter_count", False)
        and len(variables.get("params", [])) != notif_config["parameter_count"]
    ):
        # when the notif template has exact common params for both channels
        msg = f"Invalid param count. Defined {notif_config['parameter_count']} | Sent {variables}"
        raise RuntimeErrorToBoth(msg, msg)

    if (
        notif_config.get(WHA.param_count, False)
        and len(variables.get(WHA.params, [])) != notif_config[WHA.param_count]
    ):
        msg = f"Invalid WHA param count. Defined {notif_config[WHA.param_count]} | Sent {variables[WHA.params]}"
        raise RuntimeErrorToBoth(msg, msg)

    if (
        notif_config.get(EMA.param_count, False)
        and len(variables.get(EMA.params, [])) != notif_config[EMA.param_count]
    ):
        msg = f"Invalid EMA param count. Defined {notif_config[EMA.param_count]} | Sent {variables[EMA.params]}"
        raise RuntimeErrorToBoth(msg, msg)

    return True


def check_user_preference(notif_config, user_obj: User):
    """
    Checks if a user should receive the notification.
    """
    if notif_config.get("force_send", True):
        return True

    if user_obj.is_active is False:
        log.info(f"User {user_obj} is inactive!")
        return False

    return True


def get_receiver_addr(user_obj: User, egress_service):
    """
    A notification may have multiple egress services lined up like WHA, EMA, SMS.
    But a user may not have all the details provided. User may only have WHA or EMA.
    So, need to decide whether the dispatch should take place or not.

    WHA - CUR - phone present & whatsapp_opted_in | FUT -
    EMA - CUR - email should be present. FUT - email_opted_in new col
    SMS - CUR - not supported | FUT - sms_opted_in
    APP - CUR - not supported | FUT - app_opted_in

    """
    if (
        egress_service == Notifications.Egress.WHA
        and user_obj.phone_number not in CustomExceptions.NULL_VARS
        and user_obj.whatsapp_opted_in is not False
    ):
        try:
            verify_phone(user_obj.phone_number)
            return user_obj.phone_number
        except:
            return None
    elif (
        egress_service == Notifications.Egress.EMA
        and user_obj.email not in CustomExceptions.NULL_VARS
    ):
        try:
            verify_email(user_obj.email)
            return user_obj.email
        except:
            return None
    else:
        return None


import os

from jinja2 import Environment, FileSystemLoader, select_autoescape


def build_message(notif_config, variables, egress_service):
    """
    WHA - no need to build anything, since the templates are stored on FB directly.
    EMA -
    APP - the final string will be needed to be built
    """
    log.info(f"Building message for service - {egress_service}")
    if egress_service == Notifications.Egress.EMA:
        params = variables.get(EMA.params, None) or variables.get("params", [])

        if notif_config.get(EMA.html_filename, None):
            try:
                template_dir = os.path.join(
                    str(BASE_DIR), Notifications.email_templates_folder_path
                )
                env = Environment(
                    loader=FileSystemLoader(template_dir),
                    autoescape=select_autoescape(["html", "xml"]),
                )

                template_path = os.path.join(
                    template_dir, notif_config.get(EMA.html_filename)
                )
                with open(template_path, "r") as file:
                    template_content = file.read().format(
                        *params
                    )  # Format indices first

                return env.from_string(
                    template_content
                ).render()  # Render final template

            except Exception as e:
                RuntimeErrorInternalOnly(
                    f"Unable to render email template - {notif_config.get(EMA.subject)}: {e}"
                )
                return notif_config.get(EMA.msg, "").format(*params)
        else:
            return notif_config.get(EMA.msg, "").format(*params)
    return None


def notify(
    user: User,
    notif_key: str,
    variables: dict = None,
    raise_exception=False,
    mail_config: dict = None,
):
    if not user:
        log.info("ignoring notify request for none user.")
        return

    log.info(f"notify requested for - {notif_key}")
    variables = {} if variables is None else variables
    notif_config = Notifications.CONFIG_LIST[notif_key]

    if check_user_preference(notif_config, user) and is_valid(notif_config, variables):
        pass
    else:
        return

    res = None
    for call_func in notif_config["delivery_services"]:
        receiver_addr = get_receiver_addr(user, call_func)
        if not receiver_addr:
            continue

        service_code = Notifications.Egress.get_variable_name(call_func)
        log.info(
            f"Dispatching to receiver_addr = {receiver_addr} & egress_service_name - {service_code}"
        )

        log_msg = None
        try:
            message = build_message(notif_config, variables, call_func)

            res, log_msg = call_func(
                receiver_addr=receiver_addr,
                variables=variables,
                final_message=message,
                notif_config=notif_config,
                mail_config=mail_config,
            )

            log.info(f"Delivery service status - {res}")
        except Exception as e:
            log_msg = str(e)
            res = MsgStatus.SEND_FAIL.value
            RuntimeErrorInternalOnly(InternalNotification.Text.FATAL_EXCEPTION, [e])
        finally:
            MessageService.save_message(
                user_obj=user,
                receiver_addr=receiver_addr,
                api_type=APIType.OUT.value,
                message_type=MsgTypes.TEXT.value,
                content=notif_config["id"],
                delivery_service_code=service_code,
                status=res,
                log_msg=log_msg,
            )
        # if res in [
        #     MsgStatus.SEND_FAIL.value,
        #     MsgStatus.DO_NOT_SEND_IN_DEV.value,
        #     None,
        # ] or notif_config.get("dispatch_to_all", False):
        #     continue
        # else:
        #     break

    if res in [MsgStatus.SEND_FAIL.value, None] and raise_exception is True:
        raise RuntimeErrorToBoth(
            CustomExceptions.NOTIF_FAIL,
            f"Notification sending failed for - {notif_key}!",
        )

    return


@shared_task(name="utility.egress_services.send_emails_to_devs")
def send_emails_to_devs(message_key, variables=None):
    log.info(f"Mail topic -> {message_key}")
    if variables:
        final_message = message_key.format(*variables)
    else:
        final_message = message_key

    try:
        for email_addr in EMAIL_ADMINS:
            send_email(
                notif_config=Notifications.CONFIG_LIST[
                    Notifications.CUSTOM_ADMIN_EMAIL
                ],
                receiver_addr=email_addr,
                final_message=final_message,
            )
    except Exception as e:
        log.fatal(e)
