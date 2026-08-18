from egress_services.channels.email import send_email
from egress_services.channels.sms import send_sms

from ..dispatchers import EMA


class Notifications:
    email_templates_folder_path = "egress_services/egress_services/email_templates/"

    LOGIN_OTP_EMA = "LOGIN_OTP_EMA"

    class Module:
        internal = "internal"

        onboarding = "onboarding"  # otp, welcome,

        general_updates = "general_updates"

    class Egress:
        # first 3 chars to tell the service name, and val to have function
        EMA = send_email
        SMS = send_sms

        @classmethod
        def get_variable_name(cls, value):
            """
            # Example usage:
            var_name = Egress.get_variable_name(Egress.WHA)
            print(var_name)  # This will print "WHA"
            """
            # Iterate through the class attributes
            for name, val in cls.__dict__.items():
                if val == value:
                    return name

            # If the value is not found, return None
            return None

    CONFIG_LIST = {
        # FORCE SENDING ON
        LOGIN_OTP_EMA: {  # id - reference in code everywhere
            "id": LOGIN_OTP_EMA,
            "module": Module.onboarding,
            "force_send": True,
            "delivery_services": [
                Egress.EMA,
            ],
            EMA.id: None,
            EMA.subject: "BMSICL - Login OTP",
            EMA.html_filename: "login.html",
            EMA.param_count: 2,  # otp, signup_url
        },
    }
