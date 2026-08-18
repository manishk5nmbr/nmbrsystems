import urllib.parse
import urllib.request


def send_sms():
    pass


def send_sms_plivo(apikey, numbers, sender, message):
    """
    Webex by Cisco
    """
    data = urllib.parse.urlencode(
        {
            "apikey": "N2E2YzdhMzI2YTc4MzQ0ZDY0NjY1NzM1NDE2MjU5NGE=",
            "numbers": numbers,
            "message": message,
            "sender": sender,
        }
    )
    data = data.encode("utf-8")
    request = urllib.request.Request("https://api.textlocal.in/send/?")
    f = urllib.request.urlopen(request, data)
    fr = f.read()
    return fr
