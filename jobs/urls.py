from django.urls import path

from . import views

# Keep the existing public paths and add specific ownership-checked actions.
urlpatterns = [
    path("", views.JobListView.as_view(), name="job_list"),
    path("jobs/new/", views.JobCreateView.as_view(), name="job_create"),
    path("jobs/mine/", views.MyJobListView.as_view(), name="my_jobs"),
    path("jobs/<int:pk>/", views.JobDetailView.as_view(), name="job_detail"),
    path("jobs/<int:pk>/edit/", views.JobUpdateView.as_view(), name="job_edit"),
    path("jobs/<int:pk>/delete/", views.JobDeleteView.as_view(), name="job_delete"),
    path("jobs/<int:pk>/availability/", views.change_availability, name="job_availability"),
    path("jobs/<int:pk>/apply/", views.apply_to_job, name="apply_to_job"),
    path("jobs/<int:pk>/bookmark/", views.change_bookmark, name="job_bookmark"),
    path("jobs/<int:pk>/applicants/", views.job_applicants, name="job_applicants"),
    path("jobs/<int:pk>/applicants/<int:application_pk>/status/", views.update_application_status, name="application_status"),
    path("applications/mine/", views.MyApplicationsListView.as_view(), name="my_applications"),
    path("applications/<int:pk>/resume/", views.application_resume, name="application_resume"),
]

