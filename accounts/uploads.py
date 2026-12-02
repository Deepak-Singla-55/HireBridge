from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage, Storage, storages
from django.db import transaction
from django.utils.deconstruct import deconstructible

PHOTO_SIGNATURES = {".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".png": b"\x89PNG\r\n\x1a\n"}


@deconstructible
class PrivateStorage(Storage):
    # Keep the constructor serialized by the existing migrations. The database
    # stores the same relative names whether the files are local or in S3.
    def __init__(self, *, file_permissions_mode=0o600, directory_permissions_mode=0o700):
        self.file_permissions_mode = file_permissions_mode
        self.directory_permissions_mode = directory_permissions_mode

    @property
    def backend(self):
        if "private_uploads" in settings.STORAGES:
            return storages["private_uploads"]
        return FileSystemStorage(
            location=settings.PRIVATE_UPLOAD_ROOT,
            file_permissions_mode=self.file_permissions_mode,
            directory_permissions_mode=self.directory_permissions_mode,
        )

    def _open(self, name, mode="rb"):
        return self.backend.open(name, mode)

    def save(self, name, content, max_length=None):
        return self.backend.save(name, content, max_length=max_length)

    def exists(self, name):
        return self.backend.exists(name)

    def delete(self, name):
        self.backend.delete(name)

    def size(self, name):
        return self.backend.size(name)

    def path(self, name):
        return self.backend.path(name)

    def url(self, name):
        raise ValueError("Private uploads require an authorized download view.")


private_storage = PrivateStorage(file_permissions_mode=0o600, directory_permissions_mode=0o700)


def private_filename(instance, filename):
    return f"{instance._meta.model_name}/{uuid4().hex}{Path(filename).suffix.lower()}"


def validate_signature(upload, signatures, label):
    if upload.size > 5 * 1024 * 1024:
        raise ValidationError(f"{label} must be 5 MB or smaller.")
    signature = signatures.get(Path(upload.name).suffix.lower())
    if signature:
        position = upload.tell()
        try:
            upload.seek(0)
            if upload.read(len(signature)) == signature:
                return
        finally:
            upload.seek(position)
    raise ValidationError(f"Upload a valid {label} file.")


def validate_resume(upload):
    validate_signature(upload, {".pdf": b"%PDF-"}, "PDF")


def validate_photo(upload):
    validate_signature(upload, PHOTO_SIGNATURES, "JPEG or PNG")


def delete_after_commit(file, *, using=None):
    if file:
        storage, name = file.storage, file.name
        transaction.on_commit(lambda: storage.delete(name), using=using)

