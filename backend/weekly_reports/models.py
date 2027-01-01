from django.db import models

from common.base import BaseOrgModel

SOURCE_CHOICES = (("ai", "AI"), ("rules", "Rules"))
LANGUAGE_CHOICES = (("en", "English"), ("vi", "Vietnamese"))


class WeeklyReport(BaseOrgModel):
    """One org's Monday-to-Sunday numbers and the written summary of them.

    `metrics` is exact and computed from the database. `narrative` is written
    from `metrics` only, by a language model (`source="ai"`) or by fixed rules
    when no model is configured or its answer failed validation.
    """

    week_start = models.DateField()
    language = models.CharField(max_length=2, choices=LANGUAGE_CHOICES, default="en")
    metrics = models.JSONField(default=dict)
    narrative = models.JSONField(default=dict)
    source = models.CharField(max_length=8, choices=SOURCE_CHOICES)
    model_name = models.CharField(max_length=80, blank=True, default="")
    warnings = models.JSONField(default=list, blank=True)
    emailed_at = models.DateTimeField(null=True, blank=True)

    class Meta(BaseOrgModel.Meta):
        db_table = "weekly_report"
        ordering = ("-week_start",)
        constraints = [
            models.UniqueConstraint(
                fields=["org", "week_start"], name="weekly_report_org_week_unique"
            )
        ]

    def __str__(self):
        return f"Weekly report {self.week_start} ({self.org_id})"
