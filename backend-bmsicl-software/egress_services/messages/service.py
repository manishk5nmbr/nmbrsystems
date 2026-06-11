import time

from django.conf import settings

from authentication.service import UserService
from utility.apps import log
from egress_services.egress_services.messages.models import Messages


class MessageService:
    @classmethod
    def save_message(
        cls,
        user_obj,
        receiver_addr,
        api_type,
        message_type,
        content,
        delivery_service_code,
        status,
        log_msg="",
        timestamp=None,
    ):
        log_msg = str(log_msg)
        if len(log_msg) >= 1000:
            log_msg = log_msg[:1000]  # first 1000 chars

        content = str(content)
        if len(content) >= 1000:
            content = content[:1000]  # first 1000 chars

        if user_obj is None:
            # it may get difficult for some caller fns to know the user_obj, so in those cases get the id from DB.
            user_id = UserService.get_user(receiver_addr, False)
        else:
            user_id = user_obj.id

        msg_body = {
            "delivery_service_id": settings.WHATSAPP_CONFIG.number_id,  # incorporate email id also.
            "user_id": user_id,
            "receiver_addr": receiver_addr,
            "api_invoke_timestamp": timestamp if timestamp else time.time(),
            "api_type": api_type,
            "message_type": message_type,
            "content": content,
            "delivery_service_code": delivery_service_code,
            "status": status,
            "status_msg": log_msg,
        }
        msg_obj = Messages.objects.create(**msg_body)
        log.info("Saved new message - {}".format(msg_obj))
        return

    @staticmethod
    def deserialize_msgs(obj: Messages):
        return {
            "receiver_addr": obj.receiver_addr,
            "content": obj.content,
            "delivery_service_code": obj.delivery_service_code,
            "status": obj.status,
            "status_msg": obj.status_msg,
            "created_date": str(obj.created_date),
        }
