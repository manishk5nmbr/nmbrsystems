import inspect
import json
import os
import random
import re
import secrets
import string
import time
from urllib.parse import quote, urlparse

import numpy as np
import psutil
from django.conf import settings
from google.auth.transport import requests
from google.oauth2 import id_token
from rest_framework import serializers

from utility.apps import log
from utility.encryption import generate_human_readable_passcode


class GenericSerializer(serializers.Serializer):
    # Define an empty dictionary or leave it as an empty tuple
    serializers.DictField()


def clean_string(input_str, default="folder"):
    cleaned = re.sub(
        r"[^a-zA-Z0-9_]", "", input_str
    )  # $ & symbols can break local path structure
    if cleaned in CustomExceptions.NULL_VARS:
        cleaned = default

    return cleaned


def get_user():
    user_id = 0
    trace_id = str(time.time_ns())
    try:
        for frame_record in inspect.stack():
            if frame_record.function == "get_response":
                request = frame_record.frame.f_locals["request"]
                trace_id = (
                    f"{request.META.get('HTTP_X_FORWARDED_FOR')}"
                    or f"{request.META.get('HTTP_CF_CONNECTING_IP')}"
                )
                if not trace_id:
                    trace_id = str(time.time_ns())
                else:
                    trace_id = trace_id[:36]
                user_id = request.user.id
                break

        log.info(f"Trace ID - {trace_id} & User ID - {user_id}")
        return int(user_id), trace_id
    except:
        log.warn("Couldn't get request.user")
        return 0, trace_id


def response_dict(data=None, msg="", stats={}, code=200, print_full_logs=False):
    """
    Usage - return JsonResponse(response_dict(data={}, code=200, print_full_logs=False))
    """
    response = {
        "meta": {"code": code, "message": msg, "data_statistics": stats},
        "data": data,
    }

    if print_full_logs:
        log.info("{}-{}".format(response["meta"], response["data"]))

    return response


def convert_to_dict(obj):
    return {key: value[0] for key, value in dict(obj).items()}


def memory_usage():
    process = psutil.Process(os.getpid())
    log.info("MEM USAGE - {}".format(process.memory_info()[0] / float(2**20)))
    return


def get_distinct_list(queryset, key_name):
    distinct_list = []
    for item in queryset:
        distinct_list.append(item[key_name])

    return list(set(distinct_list))


def log_message_reducer(log_msg):
    if log_msg is None:
        return "Success"

    log_msg = str(log_msg)
    if len(log_msg) >= 2000:
        return log_msg[:1000] + "....." + log_msg[-990:]  # first 1K and last 990 chars.

    return log_msg[:2000]


class NpEncoder(json.JSONEncoder):
    def default(self, obj):
        """
        If specified, default is a function that gets called for objects that can’t otherwise be serialized
        """
        if isinstance(obj, np.integer):
            return int(obj)
        if isinstance(obj, np.floating):
            return float(obj)
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        return super(NpEncoder, self).default(obj)


def clean_phone_number(phone_number):
    if not phone_number.isnumeric():
        raise RuntimeError("Invalid phone number")
    else:
        return phone_number


def parse_email_from_jwt(email_token):
    try:
        # Verify the token and retrieve the claims (payload)
        claims = id_token.verify_oauth2_token(email_token, requests.Request())

        # Now you can access the claims (payload) from the JWT token
        # user_id = claims.get("sub")
        email = claims.get("email").lower()
        full_name = claims.get("name", "")

        return email, full_name

    except ValueError:
        log.fatal(f"Google OAuth token is invalid for token - {email_token}")
        return None, None


def write_to_file(directory, filename, json_data):
    try:
        if settings.ACTIVE_ENVIRONMENT == "DEV":
            directory = settings.BASE_DIR + directory
            filepath = directory + f"/{filename}"
            os.makedirs(directory, exist_ok=True)
            with open(filepath, "w") as f:
                json.dump(json_data, f)
            log.info("file written")
    except Exception as e:
        log.fatal(e)


def validate_or_generate_passcode(passcode):
    if passcode in [
        None,
        "null",
        "undefined",
        "",
        " ",
    ]:  # otherwise rewrites passcodes, and people will forget.
        passcode = generate_human_readable_passcode()

    if " " in passcode:
        raise RuntimeError("Spaces are not allowed in the passcode.")

    return passcode.lower()


def get_clean_url(name, url):
    if url in CustomExceptions.NULL_VARS or url == name:  # make url from event name
        # if converting event name to url - > diff regex.
        intermediate_str = re.sub(
            r"[^a-zA-Z0-9 ]+", "", name.lower()
        ).strip()  # replace special with ''
        if intermediate_str.isnumeric():
            intermediate_str += random.choice(string.ascii_letters)
        return re.sub(
            r"[^a-zA-Z0-9]+", "-", intermediate_str
        ).lower()  # replace all spaces with '-'

    else:  # check url does not have special chars
        intermediate_str = re.sub(r"[^a-zA-Z0-9-]+", "", url)  # replace special with ''
        if intermediate_str.isnumeric():
            intermediate_str += random.choice(string.ascii_letters)
        return re.sub(
            r"[-]+", "-", intermediate_str
        ).lower()  # replace all spaces with '-'


def verify_website_url(input_str):
    """Unused"""
    if input_str in CustomExceptions.NULL_VARS:
        return None

    # Check if the input is already a valid URL
    try:
        result = urlparse(input_str)
        if all([result.scheme, result.netloc]):
            return input_str  # It's already a valid URL
    except ValueError:
        pass  # Continue to the next step

    # If not a valid URL, try to quote the string
    quoted_str = quote(input_str, safe=":/")

    # Construct a simple URL with a default scheme if needed
    default_scheme = "https"
    valid_url = f"{default_scheme}://{quoted_str}"

    return valid_url


def get_random_color():
    letters = "0123456789ABCDEF"
    random_color = "#"
    for i in range(6):
        random_color += letters[random.randint(0, 15)]
    return random_color


def generate_otp(n=4):
    max_num = 10**n - 1  # e.g., n=6 → 999999
    otp = secrets.randbelow(max_num + 1)  # 0 to max_num (inclusive)
    return f"{otp:0{n}d}"  # Pad with leading zeros


def latest_db_key():
    s3client: S3Client = S3Client()
    log.info(
        f"Fetching latest BMSICL db back up from S3 bucket - {s3client.aws_config__secure_bucket_name}"
    )
    bucket_path = "dataReports/databaseBackup/"

    try:
        response = s3client.lis_object_v2(
            s3client.aws_config__secure_bucket_name, bucket_path
        )
        latest_backup_file_list = response["Contents"]
        latest_backup_file_list.sort(key=lambda obj: obj["LastModified"], reverse=True)
        s3_key = latest_backup_file_list[0]["Key"]
        # db_bkp_pre_signed_url = s3client.generate_url_for_download_zip(s3_key)

        db_bkp_pre_signed_url = s3client.client.generate_presigned_url(
            ClientMethod="get_object",
            Params={
                "Bucket": s3client.aws_config__secure_bucket_name,
                "Key": s3_key,
                "ResponseCacheControl": f"private, max-age={s3client.MAX_SECONDS}, immutable",
            },
            ExpiresIn=s3client.MAX_SECONDS,
        )

        return s3client, db_bkp_pre_signed_url
    except:
        return s3client, None
