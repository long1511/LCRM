import logging

from celery import shared_task
from django.utils import timezone

from common.models import Org
from common.org_time import org_timezone
from common.tasks import clear_rls_context, set_rls_context
from weekly_reports.metrics import last_complete_week
from weekly_reports.models import WeeklyReport
from weekly_reports.service import email_report, generate

logger = logging.getLogger(__name__)

# Monday, in these local hours. Hourly runs, so a missed run is made up the same morning.
SEND_HOURS = range(8, 11)


def _monday_morning(org, now):
    with org_timezone(org):
        local = timezone.localtime(now)
    return local.weekday() == 0 and local.hour in SEND_HOURS


@shared_task
def send_weekly_reports(now=None):
    """One hourly pass: (sent, failed)."""
    now = now or timezone.now()
    sent = failed = 0
    for org in Org.objects.filter(is_active=True):
        if not _monday_morning(org, now):
            continue
        set_rls_context(org.id)
        try:
            week = last_complete_week(org, now)
            report = WeeklyReport.objects.filter(org=org, week_start=week).first()
            if report and report.emailed_at:
                continue
            report = report or generate(org, week, cooldown=False)
            if email_report(report):
                sent += 1
        except Exception:
            logger.exception("Weekly report failed for org %s", org.id)
            failed += 1
        finally:
            clear_rls_context()
    return sent, failed
