from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError

from accounts.models import CandidateProfile, PrivateUpload
from accounts.uploads import upload_values, validate_photo, validate_resume
from jobs.models import Application


class Command(BaseCommand):
    help = "Copy referenced legacy uploads into the database and verify the bytes without deleting source files."

    def add_arguments(self, parser):
        parser.add_argument("--source", type=Path, default=settings.PRIVATE_UPLOAD_ROOT)
        parser.add_argument("--dry-run", action="store_true", help="Check source files without writing any rows.")

    def handle(self, *args, source, dry_run, **options):
        root = source.resolve()
        counts = {"imported": 0, "present": 0, "ready": 0, "missing": 0, "errors": 0}
        fields = (
            (CandidateProfile, "photo", validate_photo),
            (CandidateProfile, "resume", validate_resume),
            (Application, "resume", validate_resume),
        )
        for model, field, validate in fields:
            references = model.objects.exclude(**{field: ""}).values_list("pk", field)
            for pk, name in references.iterator():
                label = f"{model.__name__} #{pk} {field}"
                try:
                    path = (root / name).resolve()
                    if not path.is_relative_to(root):
                        raise ValueError("upload path is outside the source directory")
                    with path.open("rb") as stream:
                        upload = File(stream, name=path.name)
                        validate(upload)
                        values = upload_values(name, upload)
                except FileNotFoundError:
                    if PrivateUpload.objects.filter(pk=name).exists():
                        counts["present"] += 1
                    else:
                        self.stderr.write(f"Missing source file for {label}.")
                        counts["missing"] += 1
                    continue
                except (OSError, ValueError, ValidationError) as error:
                    self.stderr.write(f"Could not import {label} ({type(error).__name__}).")
                    counts["errors"] += 1
                    continue

                if dry_run and not PrivateUpload.objects.filter(pk=name).exists():
                    counts["ready"] += 1
                    continue
                created = False
                if not dry_run:
                    _, created = PrivateUpload.objects.get_or_create(pk=name, defaults=values)
                stored_size, stored_data = PrivateUpload.objects.values_list("size", "content").get(pk=name)
                if stored_size != values["size"] or stored_data != values["content"]:
                    self.stderr.write(f"Database file differs from source for {label}.")
                    counts["errors"] += 1
                else:
                    counts["imported" if created else "present"] += 1

        self.stdout.write(", ".join(f"{key}={value}" for key, value in counts.items()))
        if counts["missing"] or counts["errors"]:
            raise CommandError("Some uploads could not be imported or verified. Original files were kept.")
