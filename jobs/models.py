from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone

from accounts.models import CandidateDetails
from accounts.uploads import delete_after_commit, private_filename, private_storage, validate_resume


class JobQuerySet(models.QuerySet):
    def open(self):
        # Legacy postings have no deadline and remain open until their employer closes them.
        return self.filter(is_active=True).filter(
            Q(deadline__isnull=True) | Q(deadline__gte=timezone.localdate())
        )


class Job(models.Model):
    class Type(models.TextChoices):
        FULL_TIME = "full_time", "Full Time"
        PART_TIME = "part_time", "Part Time"
        INTERNSHIP = "internship", "Internship"
        CONTRACT = "contract", "Contract"

    class Mode(models.TextChoices):
        REMOTE = "remote", "Remote"
        HYBRID = "hybrid", "Hybrid"
        ON_SITE = "on_site", "On-site"

    title = models.CharField(max_length=200)
    company_name = models.CharField(max_length=200)
    description = models.TextField()
    location = models.CharField(max_length=100)
    salary = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    date_posted = models.DateField(auto_now_add=True)
    job_type = models.CharField(max_length=12, choices=Type, default=Type.FULL_TIME)
    work_mode = models.CharField(max_length=10, choices=Mode, default=Mode.ON_SITE)
    required_skills = models.TextField(blank=True, help_text="Separate skills with commas or new lines.")
    minimum_experience = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(80)])
    qualification = models.CharField(max_length=150, blank=True)
    openings = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    deadline = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    objects = JobQuerySet.as_manager()

    class Meta:
        ordering = ["-date_posted", "-pk"]
        indexes = [models.Index(fields=["is_active", "deadline"])]

    @property
    def is_open(self):
        return self.is_active and (self.deadline is None or self.deadline >= timezone.localdate())

    @property
    def skills(self):
        return list(dict.fromkeys(skill.strip() for line in self.required_skills.splitlines()
                                  for skill in line.split(",") if skill.strip()))

    def __str__(self):
        return self.title


class Application(CandidateDetails):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        REVIEW = "under_review", "Under Review"
        SHORTLISTED = "shortlisted", "Shortlisted"
        INTERVIEW = "interview", "Interview Scheduled"
        SELECTED = "selected", "Selected"
        REJECTED = "rejected", "Rejected"

    class Employment(models.TextChoices):
        STUDENT = "student", "Student"
        EMPLOYED = "employed", "Employed"
        SELF_EMPLOYED = "self_employed", "Self-employed"
        SEEKING = "seeking", "Seeking work"

    job = models.ForeignKey(Job, on_delete=models.CASCADE)
    applicant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    date_applied = models.DateField(auto_now_add=True)
    email = models.EmailField(blank=True)
    employment_status = models.CharField(max_length=20, choices=Employment, blank=True)
    resume = models.FileField(storage=private_storage, upload_to=private_filename, validators=[validate_resume], blank=True)
    cover_letter = models.TextField(blank=True)
    hiring_answer = models.TextField("Why should we hire you?", blank=True)
    status = models.CharField(max_length=20, choices=Status, default=Status.PENDING)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["job", "applicant"], name="unique_job_application")]

    def __str__(self):
        return f"{self.applicant} applied to {self.job}"


class Bookmark(models.Model):
    candidate = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    job = models.ForeignKey(Job, on_delete=models.CASCADE)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created", "-pk"]
        constraints = [models.UniqueConstraint(fields=["candidate", "job"], name="unique_job_bookmark")]


@receiver(post_delete, sender=Application)
def delete_application_resume(sender, instance, using, **kwargs):
    delete_after_commit(instance.resume, using=using)

