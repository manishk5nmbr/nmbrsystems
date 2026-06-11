class EgressCodes:
    WHA = "WHA"
    EMA = "EMA"
    SMS = "SMS"
    APP = "APP"


class WHA:
    id = "wha_id"
    param_count = "wha_param_count"
    lang = "wha_lang"
    msg = "wha_msg"
    btn_config = "wha_btn_config"

    params = "wha_params"
    btn_params = "wha_btn_params"


class EMA:
    id = "ema_id"
    param_count = "ema_param_count"
    subject = "ema_subject"
    html_filename = "wha_html_filename"
    msg = "ema_msg"

    params = "ema_params"


class InternalNotification:
    class Channels:
        SALES = "#app-sales"
        TECH = "#app-tech"
        FINANCE = "#app-finance"

    class EventTypes:
        BIZ_SIGNUP = "Business Signup"
        EVENT_CREATED = "Event Created"
        TXN_INIT = "Transaction Initiated"
        TXN_SUCCESS = "Payment Received"
        DATA_EXPIRED = "Data Expired"
        PLAN_CANCELED = "Plan Canceled"

    class Text:
        FATAL_EXCEPTION = "Internal Notification! - {0}"
        METABASE_FAIL = "Data analytics job - API Call to metabase failed."
        FACREG_FAIL = "Module - facreg-notifications-FACIAL_RECOG_NEW_PHOTOS | Data - {0} | Error - {1}"
        DB_BKP_FAIL = "Database backup failed with error {0}"

        STRIPE_PLAN_CHANGE = "Plan change done on Admin must be done on Stripe also to be consistent with changes for plan - {0} & stripe price id - {1}"
