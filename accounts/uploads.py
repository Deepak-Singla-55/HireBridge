from mimetypes import guess_type
from pathlib import Path, PurePosixPath
from uuid import uuid4

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.db import transaction
from django.utils.deconstruct import deconstructible

PHOTO_SIGNATURES = {".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".png": b"\x89PNG\r\n\x1a\n"}
MAX_UPLOAD_SIZE = 5 * 1024 * 1024


def upload_values(name, content):
    content.seek(0)
    data = content.read(MAX_UPLOAD_SIZE + 1)
    if len(data) > MAX_UPLOAD_SIZE:
        raise ValidationError("Private uploads must be 5 MB or smaller.")
    original = PurePosixPath((content.name or name).replace("\\", "/")).name
    content_type = getattr(content, "content_type", None) or guess_type(original)[0]
    return {
        "original_filename": original[:255],
        "content_type": (content_type or "application/octet-stream")[:255],
        "size": len(data),
        "content": data,
    }


@deconstructible
class PrivateStorage(Storage):
    # Historical migrations still pass these filesystem permissions.
    def __init__(self, *, file_permissions_mode=0o600, directory_permissions_mode=0o700):
        pass

    def _open(self, name, mode="rb"):
        if mode != "rb":
            raise ValueError("Private uploads can only be opened for binary reading.")
        try:
            original, content = self._files().values_list("original_filename", "content").get(pk=name)
        except ObjectDoesNotExist as error:
            raise FileNotFoundError(name) from error
        return ContentFile(bytes(content), name=original)

    def _save(self, name, content):
        self._files().create(name=name, **upload_values(name, content))
        return name

    def exists(self, name):
        return self._files().filter(pk=name).exists()

    def delete(self, name):
        self._files().filter(pk=name).delete()

    def size(self, name):
        try:
            return self._files().values_list("size", flat=True).get(pk=name)
        except ObjectDoesNotExist as error:
            raise FileNotFoundError(name) from error

    @staticmethod
    def _files():
        # Import lazily because models and migrations reference this backend.
        from .models import PrivateUpload

        return PrivateUpload.objects

    def url(self, name):
        raise ValueError("Private uploads require an authorized download view.")


private_storage = PrivateStorage(file_permissions_mode=0o600, directory_permissions_mode=0o700)


def private_filename(instance, filename):
    return f"{instance._meta.model_name}/{uuid4().hex}{Path(filename).suffix.lower()}"


def validate_signature(upload, signatures, label):
    if upload.size > MAX_UPLOAD_SIZE:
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

