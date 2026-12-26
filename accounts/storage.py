import os
import uuid

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateMediaStorage(FileSystemStorage):
    """Store sensitive candidate files outside public MEDIA_ROOT."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    @property
    def base_location(self):
        return os.fspath(settings.PRIVATE_MEDIA_ROOT)

    @property
    def location(self):
        return os.path.abspath(self.base_location)


private_media_storage = PrivateMediaStorage()


def candidate_photo_upload_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    if ext not in {'.jpg', '.jpeg', '.png', '.webp'}:
        ext = '.jpg'
    return f'candidate_photos/{instance.user_id}/{uuid.uuid4().hex}{ext}'


def candidate_resume_upload_path(instance, filename):
    return f'candidate_resumes/{instance.user_id}/{uuid.uuid4().hex}.pdf'


def application_resume_upload_path(instance, filename):
    return f'application_resumes/{instance.applicant_id}/{uuid.uuid4().hex}.pdf'
