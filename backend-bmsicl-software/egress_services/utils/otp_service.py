import time
from datetime import datetime

import requests
from dateutil import parser
from django.conf import settings

from authentication.models import User
from authentication.service import UserService
from BMSICL.constants import (
    ENVIRONMENTS,
    APIType,
    CustomExceptions,
    MsgStatus,
    MsgTypes,
)
from BMSICL.redis import RedisClient
from BMSICL.settings import ACTIVE_ENVIRONMENT
from utility.exception_handler import RuntimeErrorInternalOnly
from egress_services.apps import log
from egress_services.egress_services import (
    WHA,
    EgressCodes,
    MessageService,
    Notifications,
    notify,
)


def send_otp(phone_number: str, user_obj=None):
    if settings.OTP_LESS_CONFIG.enabled:
        return send_otp_via_otpless(phone_number)
    else:
        return send_otp_via_meta(phone_number, user_obj)


def verify_otp(order_id: str, otp: str, phone_number: str, resend=False, user_obj=True):
    if settings.OTP_LESS_CONFIG.enabled or (order_id and "Otp_" in order_id):
        return verify_otp_via_otpless(order_id, otp, phone_number, resend)

    return verify_otp_via_meta(order_id, otp, phone_number, resend, user_obj)


def send_otp_via_meta(phone_number, user_obj: User):
    if (
        settings.WHATSAPP_CONFIG.enabled
        or phone_number == settings.OTP_LESS_CONFIG.local_dev_phone_num
    ):
        try:
            user_obj.phone_number = phone_number
            otp = UserService.set_otp(user_obj)
            notify(
                user=user_obj,
                notif_key=Notifications.LOGIN_OTP_WHA,
                variables={
                    WHA.params: [otp],
                    WHA.btn_params: [otp],
                },
                raise_exception=True,
            )
            otp_order_id = (
                f"meta_{user_obj.id}_{str(time.time_ns())}"  # just for normal reference
            )
            log.info(f"Saved otp via meta, order_id - {otp_order_id}")
            return otp_order_id
        except Exception as e:
            RuntimeErrorInternalOnly(f"Otp via meta failed with exc - {str(e)}")
            return send_otp_via_otpless(phone_number)
    else:
        log.info("ENABLED_WHATSAPP_MESSAGING key is set to False")
        return None


def send_otp_via_otpless(phone_number: str):
    if (
        settings.WHATSAPP_CONFIG.enabled
        or phone_number == settings.OTP_LESS_CONFIG.local_dev_phone_num
    ):
        data = {
            "phoneNumber": phone_number,
            "otpLength": 4,
            "channel": "WHATSAPP",
            "expiry": 600,  # 10 minutes
        }
        res = requests.post(
            "https://auth.otpless.app/auth/otp/v1/send",
            json=data,
            headers={
                "clientId": settings.OTP_LESS_CONFIG.client_id,
                "clientSecret": settings.OTP_LESS_CONFIG.client_secret,
            },
        )

        value = res.json()
        if res.status_code == 200:
            log.info(f"Message sent to {phone_number}")
            status = MsgStatus.SENT.value
            value = value["orderId"]
        else:
            log.info(f"Message not sent to {phone_number}")
            log.info(f"Status code: {res.status_code}")
            log.info(f"Response: {res.json()}")
            status = MsgStatus.SEND_FAIL.value
            value = value.get("message", CustomExceptions.API_ERROR)

        MessageService.save_message(
            user_obj=None,
            receiver_addr=phone_number,
            api_type=APIType.OUT.value,
            message_type=MsgTypes.TEXT.value,
            content="OTP_LESS_SEND",
            delivery_service_code=EgressCodes.WHA,
            status=status,
            log_msg=value,
        )
        if status != MsgStatus.SENT.value:
            # ex. - Invalid Phone number
            raise RuntimeError(value)

        return value
    else:
        log.info("ENABLED_WHATSAPP_MESSAGING key is set to False")
        return None


def verify_otp_via_meta(
    order_id: str, otp: str, phone_number: str, resend=False, user_obj=None
):
    if (
        settings.WHATSAPP_CONFIG.enabled
        or phone_number == settings.OTP_LESS_CONFIG.local_dev_phone_num
    ):
        if resend:
            log.info("Received request to resend otp.")
            send_otp_via_meta(phone_number, user_obj)
            return False, "OTP resent. Kindly re-check."
            # we are not checking the number of attempts here
        else:
            val_str: str = RedisClient.get(RedisClient.OTP, user_obj.id)

            if val_str is None:
                return False, "Otp not found. Kindly request it again."
            else:
                curr_time = datetime.now()
                vars = val_str.split("|")
                if otp != vars[0]:
                    return False, "Invalid OTP!"
                if ((curr_time - parser.parse(vars[1])).total_seconds() / 60) > 10:
                    return False, "OTP expired!"

                return True, None
    else:
        log.info("ENABLED_WHATSAPP_MESSAGING key is set to False")
        return True, None


def verify_otp_via_otpless(order_id: str, otp: str, phone_number: str, resend=False):
    """
    In Local dev - if we will not add resend in if-clause, then env file will have to be over-ridden to enable whatsapp
    config. But, the downside is that accidentally notifications will be sent to live numbers.
    """
    if (
        settings.WHATSAPP_CONFIG.enabled
        or phone_number == settings.OTP_LESS_CONFIG.local_dev_phone_num
        or resend
    ):
        log.info("Received request to resend otp.")

        data = (
            {"orderId": order_id, "otp": otp, "phoneNumber": phone_number}
            if not resend
            else {"orderId": order_id}
        )
        res = requests.post(
            "https://auth.otpless.app/auth/otp/v1/"
            + ("verify" if not resend else "resend"),
            json=data,
            headers={
                "clientId": settings.OTP_LESS_CONFIG.client_id,
                "clientSecret": settings.OTP_LESS_CONFIG.client_secret,
            },
        )

        log_msg = res.json()
        log.info(f"otpless verify api response - {log_msg}")
        if resend:
            if res.status_code == 200 and log_msg.get("orderId"):
                return False, "OTP resent. Kindly re-check."
            else:
                return False, log_msg.get(
                    "message", "Maximum OTP attempt reached. Refresh and start again."
                )
        else:
            if res.status_code == 200 and log_msg.get("isOTPVerified", False):
                return True, None
            else:
                return False, log_msg.get(
                    "reason", "Otp not found. Kindly request it again."
                )
    else:
        log.info("ENABLED_WHATSAPP_MESSAGING key is set to False")
        return True, None
