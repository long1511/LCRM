"""Weekly reports. Admin-only for every method: the report ranks members by activity.

Routes (all under /api/weekly-reports/):
    GET    /              the last 52 reports, newest first
    GET    /<id>/         one report with its metrics
    POST   /generate/     write (or rewrite) the report for a finished week
"""

from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from common.lookups import get_scoped_or_404
from common.permissions import HasOrgContext, IsOrgAdmin
from weekly_reports.metrics import last_complete_week
from weekly_reports.models import WeeklyReport
from weekly_reports.serializers import (
    GenerateRequestSerializer,
    WeeklyReportSerializer,
    WeeklyReportSummarySerializer,
)
from weekly_reports.service import TooSoon, generate

LIST_LIMIT = 52


class WeeklyReportBaseView(APIView):
    permission_classes = (IsAuthenticated, HasOrgContext, IsOrgAdmin)


class WeeklyReportListView(WeeklyReportBaseView):
    @extend_schema(
        tags=["Weekly reports"],
        operation_id="weekly_reports_list",
        responses={
            200: inline_serializer(
                name="WeeklyReportListResponse",
                fields={"reports": WeeklyReportSummarySerializer(many=True)},
            )
        },
    )
    def get(self, request):
        reports = WeeklyReport.objects.filter(org=request.profile.org)[:LIST_LIMIT]
        return Response(
            {"reports": WeeklyReportSummarySerializer(reports, many=True).data}
        )


class WeeklyReportDetailView(WeeklyReportBaseView):
    @extend_schema(tags=["Weekly reports"], responses=WeeklyReportSerializer)
    def get(self, request, pk):
        report = get_scoped_or_404(WeeklyReport, pk, request.profile.org)
        return Response(WeeklyReportSerializer(report).data)


class WeeklyReportGenerateView(WeeklyReportBaseView):
    @extend_schema(
        tags=["Weekly reports"],
        request=GenerateRequestSerializer,
        responses={
            201: WeeklyReportSerializer,
            429: inline_serializer(
                name="WeeklyReportTooSoon",
                fields={
                    "error": serializers.BooleanField(),
                    "errors": serializers.CharField(),
                },
            ),
        },
    )
    def post(self, request):
        org = request.profile.org
        latest = last_complete_week(org)
        serializer = GenerateRequestSerializer(
            data=request.data, context={"latest": latest}
        )
        serializer.is_valid(raise_exception=True)
        week = serializer.validated_data.get("week_start") or latest
        try:
            report = generate(org, week, language=serializer.validated_data["language"])
        except TooSoon:
            return Response(
                {
                    "error": True,
                    "errors": "This week was generated a few minutes ago. Try again later.",
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        return Response(
            WeeklyReportSerializer(report).data, status=status.HTTP_201_CREATED
        )
