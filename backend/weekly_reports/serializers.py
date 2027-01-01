from rest_framework import serializers

from weekly_reports.models import LANGUAGE_CHOICES, WeeklyReport


class NarrativeSerializer(serializers.Serializer):
    headline = serializers.CharField()
    highlights = serializers.ListField(child=serializers.CharField())
    risks = serializers.ListField(child=serializers.CharField())
    actions = serializers.ListField(child=serializers.CharField())


class WeeklyReportSummarySerializer(serializers.ModelSerializer):
    headline = serializers.SerializerMethodField()

    class Meta:
        model = WeeklyReport
        fields = (
            "id",
            "week_start",
            "language",
            "source",
            "headline",
            "emailed_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_headline(self, obj) -> str:
        return obj.narrative.get("headline", "")


class WeeklyReportSerializer(serializers.ModelSerializer):
    narrative = NarrativeSerializer()
    metrics = serializers.JSONField()
    warnings = serializers.ListField(child=serializers.CharField())

    class Meta:
        model = WeeklyReport
        fields = (
            "id",
            "week_start",
            "language",
            "metrics",
            "narrative",
            "source",
            "model_name",
            "warnings",
            "emailed_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class GenerateRequestSerializer(serializers.Serializer):
    week_start = serializers.DateField(required=False)
    language = serializers.ChoiceField(choices=LANGUAGE_CHOICES, default="en")

    def validate_week_start(self, value):
        if value.weekday() != 0:
            raise serializers.ValidationError("week_start must be a Monday.")
        if value > self.context["latest"]:
            raise serializers.ValidationError(
                "Only a week that has ended can be reported."
            )
        return value
