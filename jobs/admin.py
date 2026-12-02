from django.contrib import admin

from .models import Application, Bookmark, Job


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ("title", "company_name", "location", "job_type", "work_mode", "salary", "is_active", "deadline")
    list_filter = ("job_type", "work_mode", "is_active", "date_posted")
    search_fields = ("title", "company_name", "required_skills", "location")
    list_select_related = ("posted_by",)


@admin.register(Application)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ("applicant", "job", "date_applied", "status")
    list_editable = ("status",)
    list_filter = ("status", "date_applied")
    search_fields = ("full_name", "applicant__username", "job__title", "skills")
    list_select_related = ("applicant", "job")
    exclude = ("resume",)


@admin.register(Bookmark)
class BookmarkAdmin(admin.ModelAdmin):
    list_display = ("candidate", "job", "created")
    search_fields = ("candidate__username", "job__title")
    list_filter = ("created",)
    list_select_related = ("candidate", "job")

