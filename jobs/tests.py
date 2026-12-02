from datetime import timedelta
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.storage import storages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import CandidateProfile
from .models import Application, Bookmark, Job
from .recommendations import match_skills


def pdf(content=b"%PDF-1.7\nresume", name="resume.pdf"):
    return SimpleUploadedFile(name, content, content_type="application/pdf")


class PortalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.employer = users.create_user("owner", role="employer")
        cls.other_employer = users.create_user("other-employer", role="employer")
        cls.candidate = users.create_user("candidate", email="candidate@example.com", first_name="Asha")
        cls.other_candidate = users.create_user("other-candidate")
        cls.base_job = {
            "title": "Backend Intern", "company_name": "Example Systems", "description": "Build internal tools.",
            "location": "Pune", "salary": "25000", "job_type": Job.Type.INTERNSHIP, "work_mode": Job.Mode.HYBRID,
            "required_skills": "Python, Django", "minimum_experience": 0, "qualification": "BTech",
            "openings": 2, "deadline": timezone.localdate() + timedelta(days=7), "is_active": True,
        }
        cls.job = Job.objects.create(**cls.base_job, posted_by=cls.employer)

    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        storage = override_settings(PRIVATE_UPLOAD_ROOT=root.name)
        storage.enable()
        self.addCleanup(storage.disable)

    def job_url(self, name):
        return reverse(name, args=[self.job.pk])

    def application_data(self):
        return {
            "full_name": "Asha Rao", "email": self.candidate.email, "phone": "+91 1234567890", "location": "Pune",
            "qualification": "BTech", "college": "Example University", "graduation_year": timezone.localdate().year,
            "skills": "Python", "experience": 0, "employment_status": "student", "cover_letter": "I build web apps.",
            "hiring_answer": "I have experience with Python.",
        }

    def submit(self, **extra):
        self.client.force_login(self.candidate)
        return self.client.post(self.job_url("apply_to_job"), {**self.application_data(), **extra})

    def make_job(self, **updates):
        return Job.objects.create(**{**self.base_job, "posted_by": self.employer, **updates})

    def test_employer_only_creation_and_dashboard(self):
        url = reverse("job_create")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.candidate)
        self.assertEqual(self.client.post(url, self.base_job).status_code, 403)
        self.assertEqual(self.client.get(reverse("my_jobs")).status_code, 403)
        self.client.force_login(self.employer)
        self.assertContains(self.client.get(url), "Application deadline")
        response = self.client.post(url, {**self.base_job, "title": "New Job", "posted_by": self.other_employer.pk})
        self.assertRedirects(response, reverse("my_jobs"))
        self.assertEqual(Job.objects.get(title="New Job").posted_by, self.employer)
        self.assertContains(self.client.get(reverse("my_jobs")), "New Job")

    def test_edit_close_reopen_delete_and_ownership(self):
        self.client.force_login(self.other_employer)
        for name in ("job_edit", "job_delete", "job_availability"):
            self.assertEqual(self.client.post(self.job_url(name), {"action": "close"}).status_code, 404)
        self.client.force_login(self.employer)
        self.assertContains(self.client.get(self.job_url("job_edit")), "Backend Intern")
        self.assertRedirects(
            self.client.post(self.job_url("job_edit"), {**self.base_job, "title": "Edited internship"}),
            reverse("my_jobs"),
        )
        self.job.refresh_from_db()
        self.assertEqual(self.job.title, "Edited internship")
        availability = self.job_url("job_availability")
        self.assertEqual(self.client.get(availability).status_code, 405)
        self.client.post(availability, {"action": "close"})
        self.assertFalse(Job.objects.get(pk=self.job.pk).is_open)
        self.client.post(availability, {"action": "reopen"})
        self.assertTrue(Job.objects.get(pk=self.job.pk).is_open)
        self.assertContains(self.client.get(self.job_url("job_delete")), "Delete Edited internship")
        self.assertTrue(Job.objects.filter(pk=self.job.pk).exists())
        self.assertRedirects(self.client.post(self.job_url("job_delete")), reverse("my_jobs"))
        self.assertFalse(Job.objects.filter(pk=self.job.pk).exists())

    def test_search_fields_filters_sorting_and_pagination(self):
        self.make_job(title="Expired card", deadline=timezone.localdate() - timedelta(days=1))
        self.make_job(title="Closed card", is_active=False)
        self.make_job(
            title="Frontend contract", description="React optimization", required_skills="JavaScript",
            salary=75000, job_type=Job.Type.CONTRACT, work_mode=Job.Mode.REMOTE,
            minimum_experience=3, location="Delhi", company_name="Other company",
        )
        url = reverse("job_list")
        for keyword in ("Backend", "Example Systems", "Django", "internal tools", "Pune"):
            results = self.client.get(url, {"q": keyword}).context["all_jobs"]
            self.assertEqual(list(results), [self.job])
        query = {"location": "pun", "job_type": "internship", "work_mode": "hybrid",
                 "min_salary": 25000, "max_salary": 30000, "experience": 0, "fresher": "on", "sort": "highest"}
        self.assertEqual(list(self.client.get(url, query).context["all_jobs"]), [self.job])
        for sort, expected in (("highest", "Frontend contract"), ("lowest", self.job.title),
                               ("oldest", self.job.title), ("latest", "Frontend contract")):
            response = self.client.get(url, {"sort": sort})
            self.assertEqual(response.context["all_jobs"][0].title, expected)
            self.assertEqual(response.context["paginator"].count, 2)
        self.assertContains(self.client.get(url, {"min_salary": 2, "max_salary": 1}), "Maximum pay must")
        self.assertContains(self.client.get(url, {"job_type": "invalid", "experience": -1}), "Select a valid choice")
        self.assertContains(self.client.get(url, {"q": "Nothing matches this"}), "No jobs match")
        for i in range(10):
            self.make_job(title=f"Python role {i}")
        response = self.client.get(url, {"q": "Python", "sort": "latest"})
        self.assertEqual(len(response.context["all_jobs"]), 9)
        self.assertContains(response, "q=Python&amp;sort=latest&amp;page=2")
        self.assertEqual(len(self.client.get(url, {"q": "Python", "page": 2}).context["all_jobs"]), 2)

    def test_application_submit_duplicate_and_prefill(self):
        self.client.force_login(self.candidate)
        response = self.client.get(self.job_url("apply_to_job"))
        self.assertEqual(response.context["form"].initial["email"], self.candidate.email)
        self.assertEqual(response.context["form"].initial["full_name"], "Asha")
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertRedirects(self.submit(resume=pdf()), reverse("my_applications"))
        application = Application.objects.get()
        self.assertEqual(application.status, Application.Status.PENDING)
        self.assertEqual(application.experience, 0)
        self.assertEqual(application.full_name, "Asha Rao")
        self.assertContains(self.client.get(reverse("my_applications")), "Download submitted resume")
        self.assertRedirects(self.submit(resume=pdf()), reverse("my_applications"))
        self.assertEqual(Application.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Application.objects.create(job=self.job, applicant=self.candidate)

    def test_resume_validation(self):
        for file, error in [
            (pdf(name="resume.txt"), "Upload a valid PDF file."),
            (pdf(b"wrong format"), "Upload a valid PDF file."),
            (pdf(b"%PDF-" + b" " * (5 * 1024 * 1024)), "PDF must be 5 MB or smaller."),
        ]:
            self.assertContains(self.submit(resume=file), error)
        self.assertContains(self.submit(), "Attach a PDF resume")
        self.assertFalse(Application.objects.exists())

    def test_application_role_deadline_and_closed_state(self):
        url = self.job_url("apply_to_job")
        self.client.force_login(self.employer)
        self.assertEqual(self.client.post(url, self.application_data()).status_code, 403)
        for updates in ({"deadline": timezone.localdate() - timedelta(days=1)}, {"deadline": None, "is_active": False}):
            Job.objects.filter(pk=self.job.pk).update(**updates)
            self.assertRedirects(self.submit(resume=pdf()), self.job_url("job_detail"))
        self.assertFalse(Application.objects.exists())
        Job.objects.filter(pk=self.job.pk).update(deadline=timezone.localdate(), is_active=True)
        self.assertRedirects(self.submit(resume=pdf()), reverse("my_applications"))

    def test_default_resume_and_fields_are_independent_snapshots(self):
        profile = CandidateProfile.objects.create(user=self.candidate, full_name="Original Name", skills="Django",
                                                  resume=pdf(b"%PDF-1.7\noriginal"))
        self.client.force_login(self.candidate)
        self.assertEqual(self.client.get(self.job_url("apply_to_job")).context["form"].initial["skills"], "Django")
        self.assertRedirects(self.submit(), reverse("my_applications"))
        application = Application.objects.get()
        self.assertNotEqual(profile.resume.name, application.resume.name)
        self.client.post(reverse("candidate_profile"), {"full_name": "Edited Name", "resume": pdf()})
        application.refresh_from_db()
        self.assertEqual(application.full_name, "Asha Rao")
        with application.resume.open() as file:
            self.assertEqual(file.read(), b"%PDF-1.7\noriginal")

    def test_applicant_access_status_updates_and_private_download(self):
        self.submit(resume=pdf())
        application = Application.objects.get()
        applicant_url = self.job_url("job_applicants")
        status_url = reverse("application_status", args=[self.job.pk, application.pk])
        resume_url = reverse("application_resume", args=[application.pk])
        self.assertEqual(self.client.get(applicant_url).status_code, 403)
        response = self.client.get(resume_url)
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.7\nresume")
        self.assertTrue(response["Content-Disposition"].startswith("attachment;"))
        self.assertIn("no-store", response["Cache-Control"])
        response.close()
        for other, expected in ((self.other_candidate, 403), (self.other_employer, 404)):
            self.client.force_login(other)
            self.assertEqual(self.client.get(resume_url).status_code, 404)
            self.assertEqual(self.client.get(applicant_url).status_code, expected)
            self.assertEqual(self.client.post(status_url, {"status": "selected"}).status_code, expected)
        self.client.force_login(self.employer)
        self.assertContains(self.client.get(applicant_url, {"q": "Python"}), "Asha Rao")
        self.assertContains(self.client.get(applicant_url, {"q": "asha", "status": "pending"}), "Asha Rao")
        self.assertContains(self.client.get(applicant_url, {"status": "selected"}), "No applicants found")
        self.assertEqual(self.client.get(status_url).status_code, 405)
        other_job = self.make_job(title="Other job")
        self.assertEqual(self.client.post(reverse("application_status", args=[other_job.pk, application.pk]),
                                          {"status": "selected"}).status_code, 404)
        self.client.post(status_url, {"status": "invalid"})
        application.refresh_from_db()
        self.assertEqual(application.status, "pending")
        self.assertRedirects(self.client.post(status_url, {"status": "shortlisted"}), applicant_url)
        application.refresh_from_db()
        self.assertEqual(application.status, "shortlisted")
        owner_download = self.client.get(resume_url)
        self.assertEqual(owner_download.status_code, 200)
        owner_download.close()
        strict_client = Client(enforce_csrf_checks=True)
        strict_client.force_login(self.employer)
        self.assertEqual(strict_client.post(status_url, {"status": "selected"}).status_code, 403)
        self.client.force_login(self.candidate)
        self.assertContains(self.client.get(reverse("my_applications")), 'status-shortlisted')
        self.assertEqual(self.client.get("/private_uploads/" + application.resume.name).status_code, 404)

    def test_bookmarks_and_recommendations(self):
        self.client.force_login(self.candidate)
        CandidateProfile.objects.create(user=self.candidate, skills="  python, PYTHON\nSQL  ")
        url = self.job_url("job_bookmark")
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertContains(self.client.get(self.job_url("job_detail")), "Save job")
        for _ in range(2):
            self.client.post(url, {"action": "save"})
        self.assertEqual(Bookmark.objects.filter(candidate=self.candidate).count(), 1)
        dashboard = self.client.get(reverse("my_applications"))
        self.assertContains(dashboard, "50% match")
        self.assertEqual(dashboard.context["recommendations"][0]["matching"], ["python"])
        self.assertEqual(dashboard.context["recommendations"][0]["missing"], ["django"])
        self.assertRedirects(self.client.post(url, {"action": "remove", "dashboard": "1"}), reverse("my_applications"))
        self.assertFalse(Bookmark.objects.exists())
        self.assertEqual(match_skills("Python", "")["percentage"], 0)
        self.assertEqual(match_skills("Django, python", "python\nDjango, PYTHON")["percentage"], 100)

    def test_deleting_job_removes_private_resume_after_commit(self):
        self.submit(resume=pdf())
        resume = Application.objects.get().resume
        self.assertTrue(resume.storage.exists(resume.name))
        self.client.force_login(self.employer)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(self.job_url("job_delete")), reverse("my_jobs"))
        self.assertFalse(resume.storage.exists(resume.name))

    def test_configured_private_backend_still_requires_download_permission(self):
        backend_settings = {
            **settings.STORAGES,
            "private_uploads": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        }
        with override_settings(STORAGES=backend_settings):
            self.assertRedirects(self.submit(resume=pdf()), reverse("my_applications"))
            application = Application.objects.get()
            storage = storages["private_uploads"]
            self.assertTrue(storage.exists(application.resume.name))
            with self.assertRaises(ValueError):
                application.resume.url
            url = reverse("application_resume", args=[application.pk])
            self.client.force_login(self.other_employer)
            self.assertEqual(self.client.get(url).status_code, 404)
            self.client.force_login(self.employer)
            response = self.client.get(url)
            try:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.7\nresume")
                self.assertIn("no-store", response["Cache-Control"])
            finally:
                response.close()
            storage.delete(application.resume.name)
            self.assertEqual(self.client.get(url).status_code, 404)

