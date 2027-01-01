import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import connection, migrations, models

from common.rls import get_disable_policy_sql, get_enable_policy_sql

# Registered in common/rls/__init__.py:ORG_SCOPED_TABLES.
TABLE = "weekly_report"


def enable_rls(apps, schema_editor):
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        cursor.execute(get_enable_policy_sql(TABLE))


def disable_rls(apps, schema_editor):
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        cursor.execute(get_disable_policy_sql(TABLE))


class Migration(migrations.Migration):
    initial = True

    # RLS policy creation cannot run inside an atomic block.
    atomic = False

    dependencies = [
        ("common", "0087_org_confirm_signer_email"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="WeeklyReport",
            fields=[
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="Created At"),
                ),
                (
                    "updated_at",
                    models.DateTimeField(
                        auto_now=True, verbose_name="Last Modified At"
                    ),
                ),
                (
                    "id",
                    models.UUIDField(
                        db_index=True,
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                        unique=True,
                    ),
                ),
                ("week_start", models.DateField()),
                (
                    "language",
                    models.CharField(
                        choices=[("en", "English"), ("vi", "Vietnamese")],
                        default="en",
                        max_length=2,
                    ),
                ),
                ("metrics", models.JSONField(default=dict)),
                ("narrative", models.JSONField(default=dict)),
                (
                    "source",
                    models.CharField(
                        choices=[("ai", "AI"), ("rules", "Rules")], max_length=8
                    ),
                ),
                (
                    "model_name",
                    models.CharField(blank=True, default="", max_length=80),
                ),
                ("warnings", models.JSONField(blank=True, default=list)),
                ("emailed_at", models.DateTimeField(blank=True, null=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="%(class)s_created_by",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="Created By",
                    ),
                ),
                (
                    "org",
                    models.ForeignKey(
                        help_text="Organization this record belongs to",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="%(class)s_set",
                        to="common.org",
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="%(class)s_updated_by",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="Last Modified By",
                    ),
                ),
            ],
            options={
                "db_table": "weekly_report",
                "ordering": ("-week_start",),
                "indexes": [
                    models.Index(
                        fields=["org", "-created_at"],
                        name="weekly_repo_org_id_ae15a2_idx",
                    )
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("org", "week_start"),
                        name="weekly_report_org_week_unique",
                    )
                ],
            },
        ),
        migrations.RunPython(enable_rls, reverse_code=disable_rls),
    ]
