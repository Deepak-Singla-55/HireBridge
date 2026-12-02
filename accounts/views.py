from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from .forms import CandidateProfileForm, CustomCreationForm
from .models import CandidateProfile
from .uploads import delete_after_commit


@require_http_methods(["GET", "HEAD", "POST"])
def signup(request):
    if request.user.is_authenticated:
        return redirect("job_list")
    form = CustomCreationForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        form.save()
        messages.success(request, "Account created. Sign in to get started.")
        return redirect("login")
    return render(request, "signup.html", {"form": form})


@login_required
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def edit_profile(request):
    if request.user.role != "seeker":
        raise PermissionDenied
    if request.method == "POST":
        with transaction.atomic():
            profile = CandidateProfile.objects.select_for_update().filter(user=request.user).first()
            profile = profile or CandidateProfile(user=request.user)
            previous_files = [file for file in (profile.photo, profile.resume) if file]
            form = CandidateProfileForm(request.POST, request.FILES, instance=profile)
            if form.is_valid():
                profile = form.save()
                current_names = {profile.photo.name, profile.resume.name}
                for file in previous_files:
                    if file.name not in current_names:
                        delete_after_commit(file)
                messages.success(request, "Profile saved.")
                return redirect("candidate_profile")
        # An invalid bound ModelForm may have changed the in-memory file fields.
        profile = CandidateProfile.objects.filter(user=request.user).first()
    else:
        profile = getattr(request.user, "candidate_profile", None)
        initial = {} if profile else {"full_name": request.user.get_full_name()}
        form = CandidateProfileForm(instance=profile, initial=initial)
    return render(request, "candidate_profile.html", {"form": form, "profile": profile})


def private_file_response(file, *, filename, content_type, attachment=True):
    if not file:
        raise Http404
    try:
        stream = file.open("rb")
    except FileNotFoundError as error:
        raise Http404 from error
    response = FileResponse(stream, as_attachment=attachment, filename=filename, content_type=content_type)
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
@never_cache
@require_safe
def profile_document(request, kind):
    if request.user.role != "seeker":
        raise PermissionDenied
    profile = get_object_or_404(CandidateProfile, user=request.user)
    if kind == "resume":
        return private_file_response(profile.resume, filename="profile-resume.pdf", content_type="application/pdf")
    if kind == "photo":
        extension = Path(profile.photo.name or "").suffix
        content_type = "image/png" if extension == ".png" else "image/jpeg"
        return private_file_response(profile.photo, filename=f"profile{extension}", content_type=content_type, attachment=False)
    raise Http404

