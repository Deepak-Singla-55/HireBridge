from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone

from .uploads import delete_after_commit, private_filename, private_storage, validate_photo, validate_resume


def current_year():
    return timezone.localdate().year


phone_validator = RegexValidator(r"^\+?[0-9][0-9 .()\-]{5,23}$", "Enter a valid phone number.")


class CustomUser(AbstractUser):
    ROLE_CHOICES = [("employer", "Employer"), ("seeker", "Job Seeker")]
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="seeker")


class PrivateUpload(models.Model):
    # The storage name is also the identifier held by the existing FileFields.
    name = models.CharField(max_length=255, primary_key=True)
    original_filename = models.CharField(max_length=255)
    content_type = models.CharField(max_length=255)
    size = models.PositiveIntegerField()
    content = models.BinaryField()
    uploaded_at = models.DateTimeField(auto_now_add=True)


class CandidateDetails(models.Model):
    # Applications store their own snapshot of these shared profile fields.
    full_name = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=25, blank=True, validators=[phone_validator])
    location = models.CharField(max_length=100, blank=True)
    qualification = models.CharField(max_length=150, blank=True)
    college = models.CharField(max_length=180, blank=True)
    graduation_year = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1950), MaxValueValidator(current_year)]
    )
    skills = models.TextField(blank=True, help_text="Separate skills with commas or new lines.")
    experience = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(80)])
    linkedin = models.URLField(blank=True)
    github = models.URLField(blank=True)
    portfolio = models.URLField(blank=True)

    class Meta:
        abstract = True


class CandidateProfile(CandidateDetails):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="candidate_profile")
    summary = models.TextField(blank=True)
    photo = models.FileField(storage=private_storage, upload_to=private_filename, validators=[validate_photo], blank=True)
    resume = models.FileField(storage=private_storage, upload_to=private_filename, validators=[validate_resume], blank=True)

    def __str__(self):
        return f"Profile for {self.user}"


@receiver(post_delete, sender=CandidateProfile)
def delete_profile_uploads(sender, instance, using, **kwargs):
    delete_after_commit(instance.photo, using=using)
    delete_after_commit(instance.resume, using=using)

