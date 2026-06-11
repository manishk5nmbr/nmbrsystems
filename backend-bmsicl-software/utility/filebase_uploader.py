import boto3
import uuid
from django.conf import settings

session = boto3.session.Session()

s3 = session.client(
    service_name='s3',
    aws_access_key_id=settings.FILEBASE_STORAGE['AWS_ACCESS_KEY_ID'],
    aws_secret_access_key=settings.FILEBASE_STORAGE['AWS_SECRET_ACCESS_KEY'],
    endpoint_url=settings.FILEBASE_STORAGE['AWS_S3_ENDPOINT_URL'],
    region_name=settings.FILEBASE_STORAGE['AWS_DEFAULT_REGION'],
)


def upload_file_to_filebase(file_obj, folder='tenders'):
    unique_filename = f"{uuid.uuid4()}_{file_obj.name}"
    key = f"{folder}/{unique_filename}"

    s3.upload_fileobj(file_obj, settings.FILEBASE_STORAGE['AWS_STORAGE_BUCKET_NAME'], key)

    file_url = f"{settings.FILEBASE_STORAGE['AWS_S3_ENDPOINT_URL']}/{settings.FILEBASE_STORAGE['AWS_STORAGE_BUCKET_NAME']}/{key}"
    return file_url
