import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone

from common.models import Profile
from weekly_reports import narrative
from weekly_reports.metrics import collect
from weekly_reports.models import WeeklyReport

logger = logging.getLogger(__name__)

# Regenerating calls the model again, so an admin double-clicking costs once.
REGENERATE_COOLDOWN = timedelta(minutes=10)


class TooSoon(Exception):
    pass


def generate(org, week_start, *, language="en", llm=None, cooldown=True):
    existing = WeeklyReport.objects.filter(org=org, week_start=week_start).first()
    if (
        cooldown
        and existing
        and timezone.now() - existing.updated_at < REGENERATE_COOLDOWN
    ):
        raise TooSoon
    metrics = collect(org, week_start)
    text, source, model_name, warnings = narrative.write(metrics, language, llm)
    report, _ = WeeklyReport.objects.update_or_create(
        org=org,
        week_start=week_start,
        defaults={
            "language": language,
            "metrics": metrics,
            "narrative": text,
            "source": source,
            "model_name": model_name,
            "warnings": warnings,
        },
    )
    return report


def admin_recipients(org):
    return (
        Profile.objects.filter(
            org=org, is_active=True, is_app=False, user__is_active=True
        )
        .filter(Q(role="ADMIN") | Q(user__is_superuser=True))
        .exclude(user__email="")
        .select_related("user")
    )


def email_report(report):
    """Email the org's admins once. True when sent."""
    recipients = [p.user.email for p in admin_recipients(report.org)]
    if not recipients:
        return False
    # Claimed before sending, so two workers cannot both send it.
    claimed = WeeklyReport.objects.filter(pk=report.pk, emailed_at__isnull=True).update(
        emailed_at=timezone.now()
    )
    if not claimed:
        return False
    context = {
        "org_name": report.org.name,
        "week_start": report.week_start,
        "narrative": report.narrative,
        "source": report.source,
    }
    subject = f"Weekly report, week of {report.week_start:%d %b %Y}"
    body = render_to_string("weekly_report.txt", context)
    try:
        # One message per admin, so no one's address is shown to the others.
        for address in recipients:
            EmailMultiAlternatives(
                subject=subject,
                body=body,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[address],
            ).send()
    except Exception as exc:
        logger.error(
            "Weekly report email failed for org %s: %s",
            report.org_id,
            type(exc).__name__,
        )
        WeeklyReport.objects.filter(pk=report.pk).update(emailed_at=None)
        return False
    return True
