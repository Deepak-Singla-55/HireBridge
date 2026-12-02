from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import CandidateProfile, CustomUser


class CustomCreationForm(UserCreationForm):
    email = forms.EmailField()

    class Meta:
        model = CustomUser
        fields = ["username", "first_name", "last_name", "email", "role"]


class CandidateProfileForm(forms.ModelForm):
    class Meta:
        model = CandidateProfile
        exclude = ["user"]
        labels = {"resume": "Default resume", "photo": "Profile photograph"}
        widgets = {
            "photo": forms.FileInput(attrs={"accept": ".jpg,.jpeg,.png"}),
            "resume": forms.FileInput(attrs={"accept": ".pdf"}),
        }

