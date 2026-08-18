import pickle

import redis

from BMSICL.settings import log

redis_base_object = redis.Redis()


class PythonNativeRedisClient(object):
    """
    A simple redis client for storing and retrieving native python datatypes.
    >>> to_store = {'a': 1, 'b': 'A string!', 'c': [1, True, False, 14.4]}
    >>> redis_client.set('TestKey', to_store)
    True

    Usage examples -
        - RedisClient.set(RedisClient.OTP, user_id, val_str)
        - RedisClient.set(RedisClient.CURRENT_EVENT, user_id, item_obj.id)


    >>> retrieve = redis_client.get('TestKey')
    {'a': 1, 'b': 'A string!', 'c': [1, True, False, 14.4]}
    """

    """
    Keys start with phone number, because in the Redis GUI, similar starting keys are grouped together for an easy view.
    """
    OTP = "{}:otp"  # string - otp
    ONBOARDING_QUERY_PARAMS = (
        "{}:onboarding_query_params"  # userId - eventUrl=bitsians-day&passcode=abcd
    )
    CURRENT_EVENT = "{}:current_event"  # event ID : to determine if media uploads are taking place for a selected event.
    CURRENT_EVENT_FOR_GALLERY = "{}:current_event_for_gallery"  # event ID : to determine if media uploads are taking place for a selected event.
    LAST_MSG_REC_FROM_USER = "{}:last_msg_rec_from_user"  # string - msg content : to determine what media upload is taking place against
    MEDIA_UPLOAD_COUNT = (
        "{}:media_upload_count"  # int - to store the media upload count in a session
    )

    LAST_UPDATED_EVENTS = (
        "last_updated_events"  # to run event analytics after any event changes
    )
    # ONGOING_MEDIA_UPLOADS_FROM_UI = "ongoing_media_uploads_from_ui"  # to group fac-reg collection addition after media changes

    def __init__(self, redis_host=redis_base_object):
        """Initialize client."""
        self.client = redis_host

    def set(self, key, user_id, value, **kwargs):
        """
        Store a value in Redis.
        Before #441 - was user_phone_num
        After - is user_id
        """
        return self.client.set(key.format(user_id), pickle.dumps(value), **kwargs)

    def get(self, key, user_id):
        """Retrieve a value from Redis."""
        data = self.client.get(key.format(user_id))
        if data:
            data = pickle.loads(data)

            log.info(f"User - {user_id} | Key - {key[3:]} | data - {data}")
            return data
        else:
            return None

    def delete(self, key, user_id):
        # TODO - add comment if this throws error if key is missing?
        return self.client.delete(key.format(user_id))


RedisClient = PythonNativeRedisClient()
