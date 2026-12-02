from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import CandidateProfile, PrivateUpload


class AccountTests(TestCase):
    def test_signup_login_and_logout(self):
        password = "ExamplePassphrases-45"
        response = self.client.post(reverse("signup"), {
            "username": "new-candidate", "email": "new@example.com", "first_name": "New",
            "last_name": "Candidate", "role": "seeker", "password1": password, "password2": password,
        })
        self.assertRedirects(response, reverse("login"))
        user = get_user_model().objects.get(username="new-candidate")
        self.assertTrue(user.check_password(password))
        self.assertRedirects(
            self.client.post(reverse("login"), {"username": user.username, "password": password}),
            reverse("job_list"),
        )
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.assertRedirects(self.client.post(reverse("logout")), reverse("job_list"))

    def test_admin_creates_user_with_hashed_password(self):
        admin = get_user_model().objects.create_superuser("staff-admin", "admin@example.com", "LongAdminPassword-7")
        self.client.force_login(admin)
        password = "AnotherAdminFormPassphrase-78"
        response = self.client.post(reverse("admin:accounts_customuser_add"), {
            "username": "admin-created", "email": "new@example.com", "role": "employer",
            "usable_password": "true", "password1": password, "password2": password,
        })
        self.assertEqual(response.status_code, 302)
        user = get_user_model().objects.get(username="admin-created")
        self.assertEqual(user.role, "employer")
        self.assertTrue(user.check_password(password))

    def test_candidate_profile_and_private_uploads(self):
        with TemporaryDirectory() as root, override_settings(PRIVATE_UPLOAD_ROOT=root):
            candidate = get_user_model().objects.create_user("candidate", first_name="Asha")
            employer = get_user_model().objects.create_user("recruiter", role="employer")
            url = reverse("candidate_profile")
            self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")
            self.client.force_login(candidate)
            self.assertEqual(self.client.get(url).context["form"].initial["full_name"], "Asha")
            self.assertRedirects(self.client.post(url, {
                "full_name": "Asha Rao", "phone": "+91 1234567890", "experience": 0,
                "skills": "Django, Python", "resume": SimpleUploadedFile("profile.pdf", b"%PDF-1.7\nprofile"),
                "photo": SimpleUploadedFile("photo.png", b"\x89PNG\r\n\x1a\ncontents"),
            }), url)
            profile = CandidateProfile.objects.get(user=candidate)
            self.assertEqual(profile.full_name, "Asha Rao")
            self.assertEqual(profile.experience, 0)
            self.assertEqual(PrivateUpload.objects.count(), 2)
            self.assertFalse(list(Path(root).iterdir()))
            resume_url = reverse("profile_document", args=["resume"])
            response = self.client.get(resume_url)
            self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.7\nprofile")
            response.close()
            photo_response = self.client.get(reverse("profile_document", args=["photo"]))
            self.assertEqual(photo_response["Content-Type"], "image/png")
            photo_response.close()
            self.client.force_login(get_user_model().objects.create_user("other"))
            self.assertEqual(self.client.get(resume_url).status_code, 404)
            self.client.force_login(employer)
            self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.client.get(resume_url).status_code, 403)


class ImportPrivateUploadsTests(TestCase):
    def test_dry_run_import_repeat_and_missing_source_preserve_files(self):
        user = get_user_model().objects.create_user("legacy-candidate")
        name = "candidateprofile/legacy.pdf"
        CandidateProfile.objects.create(user=user, resume=name, photo="candidateprofile/missing.png")
        with TemporaryDirectory() as directory:
            original = Path(directory) / name
            original.parent.mkdir()
            content = b"%PDF-1.7\nlegacy file"
            original.write_bytes(content)
            output, errors = StringIO(), StringIO()
            with self.assertRaises(CommandError):
                call_command("import_private_uploads", source=Path(directory), dry_run=True,
                             stdout=output, stderr=errors)
            self.assertIn("ready=1", output.getvalue())
            self.assertIn("Missing source file", errors.getvalue())
            self.assertFalse(PrivateUpload.objects.exists())
            for expected in ("imported=1", "present=1"):
                output = StringIO()
                with self.assertRaises(CommandError):
                    call_command("import_private_uploads", source=Path(directory), stdout=output, stderr=errors)
                self.assertIn(expected, output.getvalue())
            self.assertEqual(PrivateUpload.objects.get(pk=name).content, content)
            self.assertEqual(original.read_bytes(), content)
            original.write_bytes(b"%PDF-1.7\ndifferent")
            with self.assertRaises(CommandError):
                call_command("import_private_uploads", source=Path(directory), stdout=output, stderr=errors)
            self.assertIn("Database file differs", errors.getvalue())
            self.assertEqual(PrivateUpload.objects.get(pk=name).content, content)

