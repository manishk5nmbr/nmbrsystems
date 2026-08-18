from rest_framework import serializers

from authentication.models import *


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            field.name for field in User._meta.fields if field.name not in ["password"]
        ]
        use_natural_foreign_keys = True
        use_natural_primary_keys = True

    @staticmethod
    def deserialize_user(obj: User):
        """
        Usage - payload = UserSerializer.deserialize_user(user_obj)
        # TODO - how can we do this conversion by default in Serializer?
        """
        payload: dict = UserSerializer(obj, many=False).data
        payload["full_name"] = obj.get_full_name()
        payload["profile_pic_s3_key"] = obj.profile_pic_url
        payload["selfie_pic_s3_key"] = obj.selfie_pic_url
        return payload
