"""The numbers behind a weekly report: one org, one Monday-to-Sunday week in the org's timezone.

Every figure here is a database count, so the written summary can be checked
against it (see narrative.check_numbers). Deal amounts are left out on purpose:
an org can hold deals in several currencies and common.money never adds them.
"""

from datetime import datetime, time, timedelta

from django.db.models import Count, Q
from django.utils import timezone

from common.models import Profile
from common.modules import module_is_available
from common.org_time import org_timezone
from interactions.models import Interaction
from leads.models import Lead
from opportunity.models import Opportunity, stage_kind_q
from opportunity.workflow import LOST, WON
from tasks.models import Task

STALE_DAYS = 7
TOP_SOURCES = 5
MAX_MEMBERS = 50
CLOSED_LEAD_STATUSES = ("converted", "closed")


def last_complete_week(org, now=None):
    """The Monday of the last full week, in the org's timezone."""
    with org_timezone(org):
        today = timezone.localdate(now or timezone.now())
    return today - timedelta(days=today.weekday() + 7)


def _change(this_week, last_week):
    pct = round((this_week - last_week) * 100 / last_week) if last_week else None
    return {
        "this_week": this_week,
        "last_week": last_week,
        "change": this_week - last_week,
        "change_pct": pct,
    }


def _member_name(profile):
    return profile.user.name or "Member"


def collect(org, week_start):
    with org_timezone(org):
        tz = timezone.get_current_timezone()
        start = datetime.combine(week_start, time.min, tzinfo=tz)
        end = start + timedelta(days=7)
        prev = (start - timedelta(days=7), start)

        profiles = (
            Profile.objects.filter(
                org=org, is_active=True, is_app=False, user__is_active=True
            )
            .select_related("user")
            .order_by("created_at")[:MAX_MEMBERS]
        )
        members = {
            p.id: {
                "name": _member_name(p),
                "interactions": 0,
                "calls": 0,
                "calls_connected": 0,
                "new_leads_assigned": 0,
                "deals_won": 0,
            }
            for p in profiles
        }

        data = {
            "week_start": week_start.isoformat(),
            "week_end": (week_start + timedelta(days=6)).isoformat(),
            "interactions": _interactions(org, start, end, prev, members),
        }
        if module_is_available(org, "leads"):
            data["leads"] = _leads(org, start, end, prev, members)
        if module_is_available(org, "deals"):
            data["deals"] = _deals(org, week_start, prev, members)
        if module_is_available(org, "tasks"):
            data["tasks"] = _tasks(org, week_start)

    data["members"] = sorted(
        members.values(), key=lambda m: (-m["interactions"], m["name"].lower())
    )
    return data


def _count_into(members, rows, key, field):
    for row in rows:
        if row[key] in members:
            members[row[key]][field] = row["n"]


def _interactions(org, start, end, prev, members):
    week = Interaction.objects.filter(
        org=org, occurred_at__gte=start, occurred_at__lt=end
    )
    last = Interaction.objects.filter(
        org=org, occurred_at__gte=prev[0], occurred_at__lt=prev[1]
    ).count()
    calls = week.filter(kind="call")
    per_member = week.values("logged_by").annotate(
        n=Count("id"),
        calls=Count("id", filter=Q(kind="call")),
        connected=Count("id", filter=Q(kind="call", outcome="connected")),
    )
    for row in per_member:
        member = members.get(row["logged_by"])
        if member:
            member.update(
                interactions=row["n"],
                calls=row["calls"],
                calls_connected=row["connected"],
            )
    total_calls = calls.count()
    connected = calls.filter(outcome="connected").count()
    return {
        "total": _change(week.count(), last),
        "by_kind": dict(
            week.values_list("kind").annotate(n=Count("id")).order_by("kind")
        ),
        "calls": total_calls,
        "calls_connected": connected,
        "connect_rate_pct": round(connected * 100 / total_calls)
        if total_calls
        else None,
    }


def _leads(org, start, end, prev, members):
    leads = Lead.objects.filter(org=org, is_sample=False)
    new = leads.filter(created_at__gte=start, created_at__lt=end)
    last = leads.filter(created_at__gte=prev[0], created_at__lt=prev[1]).count()
    sources = (
        new.values("source")
        .annotate(n=Count("id"))
        .order_by("-n", "source")[:TOP_SOURCES]
    )
    _count_into(
        members,
        new.values("assigned_to").annotate(n=Count("id", distinct=True)),
        "assigned_to",
        "new_leads_assigned",
    )
    stale_since = end - timedelta(days=STALE_DAYS)
    stale = (
        leads.filter(is_active=True, created_at__lt=stale_since)
        .exclude(status__in=CLOSED_LEAD_STATUSES)
        .filter(
            Q(last_contacted__isnull=True) | Q(last_contacted__lt=stale_since.date())
        )
        .count()
    )
    return {
        "new": _change(new.count(), last),
        "top_sources": [
            {"source": r["source"] or "unknown", "count": r["n"]} for r in sources
        ],
        "open_not_contacted_7d": stale,
        "not_contacted_days": STALE_DAYS,
    }


def _deals(org, week_start, prev, members):
    deals = Opportunity.objects.filter(org=org, is_sample=False)
    week_end = week_start + timedelta(days=6)
    closed = deals.filter(closed_on__gte=week_start, closed_on__lte=week_end)
    won = closed.filter(stage_kind_q(WON))
    won_last = deals.filter(
        stage_kind_q(WON),
        closed_on__gte=prev[0].date(),
        closed_on__lt=prev[1].date(),
    ).count()
    _count_into(
        members,
        won.values("assigned_to").annotate(n=Count("id", distinct=True)),
        "assigned_to",
        "deals_won",
    )
    return {
        "won": _change(won.count(), won_last),
        "lost": closed.filter(stage_kind_q(LOST)).count(),
    }


def _tasks(org, week_start):
    week_end = week_start + timedelta(days=6)
    still_open = Task.objects.filter(org=org, is_sample=False).exclude(
        status="Completed"
    )
    return {"open_overdue": still_open.filter(due_date__lte=week_end).count()}
