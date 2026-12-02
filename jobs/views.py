from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from accounts.views import private_file_response
from .forms import (
    JOB_SORTS, ApplicantSearchForm, ApplicationForm, ApplicationStatusForm, BookmarkForm,
    JobAvailabilityForm, JobForm, JobSearchForm,
)
from .models import Application, Bookmark, Job
from .recommendations import match_skills


def status_counts(applications, total_label):
    statuses = (Application.Status.PENDING, Application.Status.SHORTLISTED,
                Application.Status.SELECTED, Application.Status.REJECTED)
    counts = applications.aggregate(total=Count("pk"), **{
        status.value: Count("pk", filter=Q(status=status)) for status in statuses
    })
    return [(total_label, counts["total"]), *((status.label, counts[status.value]) for status in statuses)]


class EmployerRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    def test_func(self):
        return self.request.user.role == "employer"


class CandidateRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    def test_func(self):
        return self.request.user.role == "seeker"


class OwnedJobsMixin(EmployerRequiredMixin):
    # Filter before Django looks up the URL's primary key.
    def get_queryset(self):
        return super().get_queryset().filter(posted_by=self.request.user)


class JobListView(ListView):
    model = Job
    template_name = "job_list.html"
    context_object_name = "all_jobs"
    paginate_by = 9

    def get_queryset(self):
        self.search_form = JobSearchForm(self.request.GET)
        self.search_form.is_valid()
        data = self.search_form.cleaned_data
        jobs = Job.objects.open()
        if query := data.get("q"):
            jobs = jobs.filter(
                Q(title__icontains=query) | Q(company_name__icontains=query)
                | Q(required_skills__icontains=query) | Q(description__icontains=query)
                | Q(location__icontains=query)
            )
        for field, lookup in (
            ("location", "location__icontains"), ("job_type", "job_type"), ("work_mode", "work_mode"),
            ("min_salary", "salary__gte"), ("max_salary", "salary__lte"), ("experience", "minimum_experience__lte"),
        ):
            if data.get(field) not in (None, ""):
                jobs = jobs.filter(**{lookup: data[field]})
        if data.get("fresher"):
            jobs = jobs.filter(minimum_experience=0)
        return jobs.order_by(*JOB_SORTS[data.get("sort") or "latest"][1])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        query = self.request.GET.copy()
        query.pop("page", None)
        context.update(search_form=self.search_form, filters=query.urlencode(), filtered=bool(query))
        return context


class JobDetailView(DetailView):
    model = Job
    template_name = "job_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        if user.is_authenticated and user.role == "seeker":
            context["already_applied"] = Application.objects.filter(job=self.object, applicant=user).exists()
            context["bookmarked"] = Bookmark.objects.filter(job=self.object, candidate=user).exists()
        return context


class JobCreateView(EmployerRequiredMixin, CreateView):
    model = Job
    form_class = JobForm
    template_name = "job_form.html"
    success_url = reverse_lazy("my_jobs")

    def form_valid(self, form):
        # The authenticated employer owns the job regardless of submitted fields.
        form.instance.posted_by = self.request.user
        response = super().form_valid(form)
        messages.success(self.request, "Job posted.")
        return response


class JobUpdateView(OwnedJobsMixin, UpdateView):
    model = Job
    form_class = JobForm
    template_name = "job_form.html"
    success_url = reverse_lazy("my_jobs")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Job updated.")
        return response


class JobDeleteView(OwnedJobsMixin, DeleteView):
    model = Job
    template_name = "job_confirm_delete.html"
    success_url = reverse_lazy("my_jobs")
    http_method_names = ["get", "head", "post", "options"]

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Job deleted.")
        return response


class MyJobListView(OwnedJobsMixin, ListView):
    model = Job
    template_name = "my_jobs.html"
    context_object_name = "jobs"

    def get_queryset(self):
        return super().get_queryset().annotate(applicant_count=Count("application"))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        jobs = list(context["jobs"])
        active = sum(job.is_open for job in jobs)
        context["job_stats"] = [("Posted jobs", len(jobs)), ("Open jobs", active), ("Closed jobs", len(jobs) - active)]
        context["application_stats"] = status_counts(
            Application.objects.filter(job__posted_by=self.request.user), "Total applicants"
        )
        return context


@method_decorator(never_cache, name="dispatch")
class MyApplicationsListView(CandidateRequiredMixin, ListView):
    model = Application
    template_name = "my_applications.html"
    context_object_name = "applications"

    def get_queryset(self):
        return super().get_queryset().filter(applicant=self.request.user).select_related("job").order_by("-date_applied", "-pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["application_stats"] = status_counts(self.object_list, "Total applications")
        context["bookmarks"] = Bookmark.objects.filter(candidate=self.request.user).select_related("job")
        profile = getattr(self.request.user, "candidate_profile", None)
        if profile and profile.skills:
            recommendations = []
            for job in Job.objects.open().exclude(application__applicant=self.request.user).exclude(required_skills=""):
                match = match_skills(profile.skills, job.required_skills)
                if match["matching"]:
                    recommendations.append({"job": job, **match})
            context["recommendations"] = sorted(recommendations, key=lambda row: -row["percentage"])[:6]
        return context


def owned_job(user, pk):
    if user.role != "employer":
        raise PermissionDenied
    return get_object_or_404(Job, pk=pk, posted_by=user)


@login_required
@require_POST
def change_availability(request, pk):
    job = owned_job(request.user, pk)
    form = JobAvailabilityForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Choose Close or Reopen.")
    elif form.cleaned_data["action"] == "reopen" and job.deadline and job.deadline < timezone.localdate():
        messages.error(request, "Edit the application deadline before reopening this job.")
    else:
        job.is_active = form.cleaned_data["action"] == "reopen"
        job.save(update_fields=["is_active"])
        messages.success(request, "Job reopened." if job.is_active else "Job closed.")
    return redirect("my_jobs")


@login_required
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def apply_to_job(request, pk):
    if request.user.role != "seeker":
        raise PermissionDenied
    job = get_object_or_404(Job, pk=pk)
    if not job.is_open:
        messages.error(request, "Applications are closed for this job.")
        return redirect("job_detail", pk=pk)
    if Application.objects.filter(job=job, applicant=request.user).exists():
        messages.info(request, "You have already applied for this job.")
        return redirect("my_applications")

    profile = getattr(request.user, "candidate_profile", None)
    if request.method != "POST":
        form = ApplicationForm(user=request.user, profile=profile)
    else:
        form = ApplicationForm(request.POST, request.FILES, user=request.user, profile=profile)
        if form.is_valid():
            application = form.save(commit=False)
            application.applicant = request.user
            try:
                with transaction.atomic():
                    current_job = Job.objects.select_for_update().open().filter(pk=pk).first()
                    if current_job is None:
                        messages.error(request, "Applications are closed for this job.")
                        return redirect("job_detail", pk=pk)
                    application.job = current_job
                    if not application.resume:
                        # Copy the default PDF so later profile edits cannot replace the submitted document.
                        with form.default_resume.open("rb") as source:
                            application.resume = ContentFile(source.read(), name="resume.pdf")
                    application.save()
            except FileNotFoundError:
                form.add_error("resume", "Your default resume is unavailable. Attach a PDF to continue.")
            except IntegrityError:
                if application.resume and application.resume._committed:
                    application.resume.storage.delete(application.resume.name)
                if not Application.objects.filter(job=job, applicant=request.user).exists():
                    raise
                messages.info(request, "You have already applied for this job.")
                return redirect("my_applications")
            else:
                messages.success(request, "Application submitted.")
                return redirect("my_applications")
    return render(request, "job_apply.html", {"job": job, "form": form})


@login_required
@require_POST
def change_bookmark(request, pk):
    if request.user.role != "seeker":
        raise PermissionDenied
    job = get_object_or_404(Job, pk=pk)
    form = BookmarkForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Choose Save or Remove.")
    elif form.cleaned_data["action"] == "save":
        Bookmark.objects.get_or_create(candidate=request.user, job=job)
        messages.success(request, "Job saved.")
    else:
        Bookmark.objects.filter(candidate=request.user, job=job).delete()
        messages.success(request, "Job removed from saved jobs.")
    if request.POST.get("dashboard") == "1":
        return redirect("my_applications")
    return redirect("job_detail", pk=pk)


@login_required
@never_cache
@require_safe
def job_applicants(request, pk):
    job = owned_job(request.user, pk)
    applications = job.application_set.select_related("applicant").order_by("-date_applied", "-pk")
    form = ApplicantSearchForm(request.GET)
    form.is_valid()
    if query := form.cleaned_data.get("q"):
        applications = applications.filter(
            Q(full_name__icontains=query) | Q(skills__icontains=query)
            | Q(applicant__username__icontains=query, full_name="")
        )
    if status := form.cleaned_data.get("status"):
        applications = applications.filter(status=status)
    return render(request, "job_applicants.html", {
        "job": job, "applications": applications, "search_form": form, "statuses": Application.Status.choices,
    })


@login_required
@require_POST
def update_application_status(request, pk, application_pk):
    job = owned_job(request.user, pk)
    application = get_object_or_404(job.application_set, pk=application_pk)
    form = ApplicationStatusForm(request.POST, instance=application)
    if form.is_valid():
        form.save(commit=False).save(update_fields=["status"])
        messages.success(request, "Application status updated.")
    else:
        messages.error(request, "Choose a valid application status.")
    return redirect("job_applicants", pk=pk)


@login_required
@never_cache
@require_safe
def application_resume(request, pk):
    application = get_object_or_404(Application.objects.select_related("job"), pk=pk)
    user = request.user
    allowed = (
        (user.role == "seeker" and application.applicant_id == user.pk)
        or (user.role == "employer" and application.job.posted_by_id == user.pk)
    )
    if not allowed:
        raise Http404
    return private_file_response(application.resume, filename="resume.pdf", content_type="application/pdf")

