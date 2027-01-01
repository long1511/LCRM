from django.urls import path

from weekly_reports import views

app_name = "api_weekly_reports"

urlpatterns = [
    path("", views.WeeklyReportListView.as_view(), name="list"),
    path("generate/", views.WeeklyReportGenerateView.as_view(), name="generate"),
    path("<uid:pk>/", views.WeeklyReportDetailView.as_view(), name="detail"),
]
