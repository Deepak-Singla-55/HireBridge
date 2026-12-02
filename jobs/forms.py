from django import forms
from django.utils import timezone

from .models import Application, Job

JOB_SORTS = {
    "latest": ("Latest jobs", ("-date_posted", "-pk")),
    "oldest": ("Oldest jobs", ("date_posted", "pk")),
    "highest": ("Highest pay", ("-salary", "-pk")),
    "lowest": ("Lowest pay", ("salary", "-pk")),
}
APPLICATION_SECTIONS = (
    ("Personal information", ("full_name", "email", "phone", "location")),
    ("Education", ("qualification", "college", "graduation_year")),
    ("Professional information", ("skills", "experience", "employment_status", "linkedin", "github", "portfolio")),
    ("Application documents", ("resume", "cover_letter", "hiring_answer")),
)


class JobForm(forms.ModelForm):
    deadline = forms.DateField(label="Application deadline", widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))

    class Meta:
        model = Job
        fields = ["title", "company_name", "description", "location", "salary", "job_type", "work_mode",
                  "required_skills", "minimum_experience", "qualification", "openings", "deadline", "is_active"]
        labels = {"salary": "Salary or stipend (INR)", "deadline": "Application deadline"}

    def clean_deadline(self):
        deadline = self.cleaned_data["deadline"]
        if deadline < timezone.localdate() and deadline != self.instance.deadline:
            raise forms.ValidationError("Choose today or a future date.")
        return deadline


class JobSearchForm(forms.Form):
    q = forms.CharField(label="Keywords", max_length=150, required=False,
                        widget=forms.TextInput(attrs={"placeholder": "Job title, skill, or company"}))
    location = forms.CharField(max_length=100, required=False,
                               widget=forms.TextInput(attrs={"placeholder": "City or region"}))
    job_type = forms.ChoiceField(choices=[("", "All job types"), *Job.Type.choices], required=False)
    work_mode = forms.ChoiceField(choices=[("", "All work modes"), *Job.Mode.choices], required=False)
    min_salary = forms.DecimalField(label="Minimum pay (INR)", min_value=0, max_digits=10, decimal_places=2, required=False)
    max_salary = forms.DecimalField(label="Maximum pay (INR)", min_value=0, max_digits=10, decimal_places=2, required=False)
    experience = forms.IntegerField(label="Your years of experience", min_value=0, max_value=80, required=False)
    fresher = forms.BooleanField(label="Fresher opportunities only", required=False)
    sort = forms.ChoiceField(choices=[(key, value[0]) for key, value in JOB_SORTS.items()],
                             label="Sort results", required=False)

    def clean(self):
        data = super().clean()
        low, high = data.get("min_salary"), data.get("max_salary")
        if low is not None and high is not None and low > high:
            self.add_error("max_salary", "Maximum pay must be at least the minimum pay.")
        return data


class ApplicationForm(forms.ModelForm):
    profile_fields = ("full_name", "phone", "location", "qualification", "college", "graduation_year",
                      "skills", "experience", "linkedin", "github", "portfolio")

    class Meta:
        model = Application
        fields = [field for _, group in APPLICATION_SECTIONS for field in group]
        labels = {"resume": "Resume or CV", "location": "Current location", "experience": "Years of experience"}
        widgets = {"resume": forms.FileInput(attrs={"accept": ".pdf"})}

    def __init__(self, *args, user, profile=None, **kwargs):
        initial = {field: getattr(profile, field) for field in self.profile_fields} if profile else {}
        initial["full_name"] = initial.get("full_name") or user.get_full_name()
        initial["email"] = user.email
        super().__init__(*args, initial=initial, **kwargs)
        for name, field in self.fields.items():
            field.required = name not in {"linkedin", "github", "portfolio", "resume"}
        self.fields["resume"].help_text = "PDF, up to 5 MB."
        if profile and profile.resume and profile.resume.storage.exists(profile.resume.name):
            self.default_resume = profile.resume
            self.fields["resume"].help_text += " Leave blank to attach your default resume."
        else:
            self.default_resume = None

    def clean_resume(self):
        resume = self.cleaned_data["resume"]
        if not resume and not self.default_resume:
            raise forms.ValidationError("Attach a PDF resume to apply.")
        return resume

    @property
    def sections(self):
        return [(title, [self[name] for name in group]) for title, group in APPLICATION_SECTIONS]


class ApplicantSearchForm(forms.Form):
    q = forms.CharField(label="Name or skills", max_length=150, required=False)
    status = forms.ChoiceField(choices=[("", "All statuses"), *Application.Status.choices], required=False)


class ApplicationStatusForm(forms.ModelForm):
    class Meta:
        model = Application
        fields = ["status"]


class JobAvailabilityForm(forms.Form):
    action = forms.ChoiceField(choices=[("close", "Close"), ("reopen", "Reopen")])


class BookmarkForm(forms.Form):
    action = forms.ChoiceField(choices=[("save", "Save"), ("remove", "Remove")])

