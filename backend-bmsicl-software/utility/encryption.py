import base64

from Crypto.Cipher import AES
from Crypto.Random import get_random_bytes
from Crypto.Util.Padding import pad, unpad
from django.conf import settings
from xkcdpass import xkcd_password as xp

BLOCK_SIZE = AES.block_size
# ENCRYPTION_KEY = hashlib.sha256(settings.AES_KEY.encode()).digest()
ENCRYPTION_KEY = settings.AES_KEY
IV = get_random_bytes(16)
# IV = b"\x01\x23\x45\x67\x89\xAB\xCD\xEF\x00\x12\x34\x56\x78\x9A\xBC\xDE"


def generate_human_readable_passcode():
    """
    $ xkcdpass --count=5 --acrostic='chaos' --delimiter='|' --min=5 --max=6 --valid-chars='[a-z]'
    """
    wordlist = xp.generate_wordlist(wordfile=None, min_length=5, max_length=8)
    password = xp.generate_xkcdpassword(
        wordlist, numwords=2, interactive=False, acrostic=False, delimiter="_"
    )
    return password

    # The following code although works for the backend, poses difficulties in the frontend.
    # like crypto.js is unable to decrypt objects, which are encrypted by the commented code.
    # def encrypt(raw_string):
    #     raw = _pad(raw_string)
    #     iv = Random.new().read(AES.block_size)
    #     cipher = AES.new(ENCRYPTION_KEY, AES.MODE_CBC, iv)
    #     return base64.b64encode(iv + cipher.encrypt(raw.encode()))
    #
    #
    # def decrypt(encrypted_string):
    #     enc = base64.b64decode(encrypted_string)
    #     iv = enc[:AES.block_size]
    #     cipher = AES.new(ENCRYPTION_KEY, AES.MODE_CBC, iv)
    #     return _unpad(cipher.decrypt(enc[AES.block_size:])).decode('utf-8')
    #
    #
    # def _pad(s):
    #     return s + (BLOCK_SIZE - len(s) % BLOCK_SIZE) * chr(BLOCK_SIZE - len(s) % BLOCK_SIZE)
    #
    #
    # def _unpad(s):
    #     return s[:-ord(s[len(s) - 1:])]


def encrypt(raw_data):
    data = pad(raw_data.encode(), 16)
    cipher = AES.new(ENCRYPTION_KEY.encode("utf-8"), AES.MODE_CBC, IV)
    return base64.b64encode(cipher.encrypt(data)), IV


def decrypt(encrypted_data):
    enc = base64.b64decode(encrypted_data)
    cipher = AES.new(ENCRYPTION_KEY.encode("utf-8"), AES.MODE_CBC, IV)
    return unpad(cipher.decrypt(enc), 16)
