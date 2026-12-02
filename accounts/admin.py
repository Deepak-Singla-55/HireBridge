from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import CandidateProfile, CustomUser


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    # UserAdmin's add/change forms handle password hashing and password changes.
    list_display = (*UserAdmin.list_display, "role")
    list_filter = (*UserAdmin.list_filter, "role")
    fieldsets = (*UserAdmin.fieldsets, ("Portal access", {"fields": ("role",)}))
    add_fieldsets = (*UserAdmin.add_fieldsets, ("Portal access", {"fields": ("email", "role")}))


@admin.register(CandidateProfile)
class CandidateProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "full_name", "qualification", "experience")
    search_fields = ("user__username", "full_name", "skills")
    list_filter = ("experience", "graduation_year")
    exclude = ("photo", "resume")

