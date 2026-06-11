import re

from rest_framework_simplejwt.tokens import RefreshToken

from authentication.apps import log
from BMSICL.constants import CustomExceptions

# from difflib import get_close_matches


def get_tokens_for_user(user):
    log.info("Generating auth token for user - {}".format(user.username))
    refresh = RefreshToken.for_user(user)

    return {
        # "refresh": str(refresh),
        "access_token": str(refresh.access_token),
        # "expires_at": refresh.access_token["exp"],  # todo in frontend to automatically logout in frontend.
    }


# def verify_r_addrs(phone=None, email=None):
#     if phone:
#         verify_phone(phone)
#
#     if email:
#         verify_email(email)
#
#     log.info("Addresses are verified")
#     return


def verify_email(email):
    # checks for syntactical errors
    email_regex = re.compile(r"(^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$)")
    if not email_regex.match(email):
        log.warn(f"Email - {email} invalid.")
        raise RuntimeError(CustomExceptions.INVALID_EMAIL)


# def verify_phone(phone):
#     z = phonenumbers.parse(f"+{phone}", None)
#     if not phonenumbers.is_valid_number(z):
#         log.warn(f"Phone - {phone} invalid.")
#         raise RuntimeError(CustomExceptions.INVALID_PHONE_NUMBER)
