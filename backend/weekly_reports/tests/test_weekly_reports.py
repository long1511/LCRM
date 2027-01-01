import json
from datetime import date, datetime, timedelta
from datetime import timezone as dt_timezone

import pytest
from django.core import mail
from django.utils import timezone

from common.models import Profile
from interactions.models import Interaction
from leads.models import Lead
from opportunity.models import Opportunity
from tasks.models import Task
from weekly_reports import narrative
from weekly_reports.metrics import collect, last_complete_week
from weekly_reports.models import WeeklyReport
from weekly_reports.service import email_report, generate
from weekly_reports.tasks import send_weekly_reports

MONDAY = date(2026, 12, 21)
URL = "/api/weekly-reports/"


def at(day, hour=10):
    return datetime.combine(
        day, datetime.min.time(), tzinfo=dt_timezone.utc
    ) + timedelta(hours=hour)


def lead(org, created, **fields):
    obj = Lead.objects.create(
        org=org, first_name="Secret", last_name="Customer", **fields
    )
    Lead.objects.filter(pk=obj.pk).update(created_at=created)
    return obj


def touch(org, record, profile, when, kind="call", outcome="connected"):
    return Interaction.objects.create(
        org=org,
        home="lead",
        lead=record,
        kind=kind,
        outcome=outcome,
        logged_by=profile,
        occurred_at=when,
    )


@pytest.fixture
def week_data(org_a, admin_profile, user_profile):
    admin_profile.user.name = "Alice Admin"
    admin_profile.user.save()
    user_profile.user.name = "Bob Seller"
    user_profile.user.save()
    this = [
        lead(org_a, at(MONDAY + timedelta(days=d)), source="website") for d in (0, 2)
    ]
    this.append(lead(org_a, at(MONDAY + timedelta(days=6), hour=23), source="referral"))
    this[0].assigned_to.add(user_profile)
    lead(org_a, at(MONDAY), is_sample=True)
    lead(org_a, at(MONDAY - timedelta(days=3)))
    lead(org_a, at(MONDAY + timedelta(days=7)))  # next week
    old = lead(org_a, at(MONDAY - timedelta(days=30)), status="in process")
    touch(org_a, this[0], user_profile, at(MONDAY))
    touch(
        org_a,
        this[0],
        user_profile,
        at(MONDAY + timedelta(days=1)),
        outcome="no_answer",
    )
    touch(org_a, this[1], user_profile, at(MONDAY + timedelta(days=2)))
    touch(
        org_a,
        this[1],
        user_profile,
        at(MONDAY + timedelta(days=3)),
        kind="email",
        outcome="",
    )
    touch(org_a, old, user_profile, at(MONDAY - timedelta(days=2)))
    won = Opportunity.objects.create(
        org=org_a,
        name="Won",
        stage="CLOSED_WON",
        amount=100,
        closed_on=MONDAY + timedelta(days=4),
    )
    won.assigned_to.add(user_profile)
    Opportunity.objects.create(
        org=org_a,
        name="Lost",
        stage="CLOSED_LOST",
        closed_on=MONDAY + timedelta(days=1),
    )
    Task.objects.create(
        org=org_a,
        title="Late",
        status="New",
        priority="Low",
        due_date=MONDAY + timedelta(days=2),
    )
    Task.objects.create(
        org=org_a, title="Done", status="Completed", priority="Low", due_date=MONDAY
    )
    return this


class ScriptedLLM:
    model_name = "scripted"

    def __init__(self, *answers):
        self.answers = list(answers)
        self.prompts = []

    def __call__(self, system, user):
        self.prompts.append((system, user))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, str) else json.dumps(answer)


@pytest.mark.django_db
class TestMetrics:
    def test_counts_the_week_in_org_time_and_compares_with_last_week(
        self, org_a, week_data
    ):
        m = collect(org_a, MONDAY)
        assert m["week_start"] == "2026-12-21" and m["week_end"] == "2026-12-27"
        assert m["leads"]["new"] == {
            "this_week": 3,
            "last_week": 1,
            "change": 2,
            "change_pct": 200,
        }
        assert m["leads"]["top_sources"][0] == {"source": "website", "count": 2}
        # The lead from 18 Dec and the November one (last call 19 Dec, over 7 days before the week ended).
        assert m["leads"]["open_not_contacted_7d"] == 2
        assert m["interactions"]["total"]["this_week"] == 4
        assert m["interactions"]["total"]["last_week"] == 1
        assert m["interactions"]["by_kind"] == {"call": 3, "email": 1}
        assert (
            m["interactions"]["calls_connected"],
            m["interactions"]["connect_rate_pct"],
        ) == (2, 67)
        assert m["deals"] == {
            "won": {"this_week": 1, "last_week": 0, "change": 1, "change_pct": None},
            "lost": 1,
        }
        assert m["tasks"] == {"open_overdue": 1}

    def test_member_activity(self, org_a, week_data):
        members = {mem["name"]: mem for mem in collect(org_a, MONDAY)["members"]}
        assert members["Bob Seller"] == {
            "name": "Bob Seller",
            "interactions": 4,
            "calls": 3,
            "calls_connected": 2,
            "new_leads_assigned": 1,
            "deals_won": 1,
        }
        assert members["Alice Admin"]["interactions"] == 0

    def test_another_org_is_not_counted(self, org_a, org_b, week_data):
        lead(org_b, at(MONDAY))
        assert collect(org_a, MONDAY)["leads"]["new"]["this_week"] == 3

    def test_last_complete_week(self, org_a):
        assert last_complete_week(org_a, at(date(2026, 12, 30))) == MONDAY
        assert last_complete_week(org_a, at(date(2026, 12, 28))) == MONDAY


@pytest.mark.django_db
class TestNarrative:
    def test_without_a_model_fixed_rules_write_it(self, org_a, week_data, settings):
        settings.WEEKLY_REPORT_OPENAI_API_KEY = ""
        text, source, model, warnings = narrative.write(collect(org_a, MONDAY))
        assert (source, model, warnings) == ("rules", "", [])
        assert text["headline"] == "New leads: 3. Logged interactions: 4. Deals won: 1."
        assert "New leads rose from 1 to 3." in text["highlights"]
        assert any("Alice Admin" in r for r in text["risks"])

    def test_rules_in_vietnamese(self, org_a, week_data):
        text = narrative.rules_narrative(collect(org_a, MONDAY), "vi")
        assert text["headline"].startswith("Lead mới: 3")

    def test_model_sees_labels_not_names_and_names_come_back(self, org_a, week_data):
        llm = ScriptedLLM(
            {
                "headline": "3 new leads this week.",
                "highlights": ["M1 logged 4 interactions."],
                "risks": ["1 open task is overdue."],
                "actions": ["Ask M2 to log calls."],
            }
        )
        text, source, model, warnings = narrative.write(collect(org_a, MONDAY), llm=llm)
        system, user = llm.prompts[0]
        assert "Bob Seller" not in user and "Alice" not in user and "Secret" not in user
        assert "do not invent numbers" in system.lower()
        assert (source, model, warnings) == ("ai", "scripted", [])
        assert text["highlights"] == ["Bob Seller logged 4 interactions."]
        assert text["actions"] == ["Ask Alice Admin to log calls."]

    def test_sentences_with_invented_numbers_are_dropped(self, org_a, week_data):
        llm = ScriptedLLM(
            {
                "headline": "Revenue grew 45% this week.",
                "highlights": [
                    "Leads rose 200% to 3.",
                    "Calls connected 67% of the time.",
                    "12 demos booked.",
                ],
                "risks": [],
                "actions": ["Follow up within 7 days."],
            }
        )
        text, source, _, warnings = narrative.write(collect(org_a, MONDAY), llm=llm)
        assert source == "ai"
        assert text["highlights"] == [
            "Leads rose 200% to 3.",
            "Calls connected 67% of the time.",
        ]
        # The invented headline is replaced by the rules headline.
        assert text["headline"].startswith("New leads: 3")
        assert len(warnings) == 2 and "45%" in warnings[0] and "12 demos" in warnings[1]

    def test_a_bad_answer_is_retried_once(self, org_a, week_data):
        good = {"headline": "Quiet week.", "highlights": [], "risks": [], "actions": []}
        llm = ScriptedLLM("not json", good)
        text, source, _, _ = narrative.write(collect(org_a, MONDAY), llm=llm)
        assert (source, text["headline"]) == ("ai", "Quiet week.")
        assert "rejected (not valid JSON)" in llm.prompts[1][1]

    @pytest.mark.parametrize(
        "answers, reason",
        [
            (["nope", {"highlights": []}], "missing headline"),
            (
                [{"headline": "x", "risks": "not a list"}] * 2,
                "risks must be a list of strings",
            ),
            (
                [TimeoutError("key sk-123 in message")],
                "model call failed (TimeoutError)",
            ),
        ],
    )
    def test_falls_back_to_rules(self, org_a, week_data, answers, reason):
        text, source, model, warnings = narrative.write(
            collect(org_a, MONDAY), llm=ScriptedLLM(*answers)
        )
        assert (source, model) == ("rules", "")
        assert warnings == [f"AI summary unavailable, used the rules: {reason}"]
        assert "sk-123" not in warnings[0]
        assert text["headline"].startswith("New leads: 3")


@pytest.mark.django_db
class TestApi:
    def test_admin_generates_lists_and_reads(
        self, admin_client, org_a, week_data, settings
    ):
        settings.WEEKLY_REPORT_OPENAI_API_KEY = ""
        response = admin_client.post(
            f"{URL}generate/", {"week_start": "2026-12-21"}, format="json"
        )
        assert response.status_code == 201, response.data
        assert response.data["source"] == "rules"
        assert response.data["metrics"]["leads"]["new"]["this_week"] == 3

        listed = admin_client.get(URL).data["reports"]
        assert [r["id"] for r in listed] == [response.data["id"]]
        assert listed[0]["headline"].startswith("New leads: 3")
        assert admin_client.get(f"{URL}{response.data['id']}/").status_code == 200

    def test_members_cannot_see_or_generate(self, user_client, org_a):
        report = generate(org_a, MONDAY, llm=ScriptedLLM("x", "y"))
        assert user_client.get(URL).status_code == 403
        assert user_client.get(f"{URL}{report.id}/").status_code == 403
        assert user_client.post(f"{URL}generate/", {}, format="json").status_code == 403

    def test_another_orgs_report_is_not_found(self, org_b_client, org_a):
        report = generate(org_a, MONDAY, llm=ScriptedLLM("x", "y"))
        assert org_b_client.get(f"{URL}{report.id}/").status_code == 404
        assert org_b_client.get(URL).data["reports"] == []

    @pytest.mark.parametrize("week", ["2026-12-22", "2099-01-05"])
    def test_week_must_be_a_finished_monday(self, admin_client, week):
        response = admin_client.post(
            f"{URL}generate/", {"week_start": week}, format="json"
        )
        assert response.status_code == 400
        assert "week_start" in response.data

    def test_regenerating_right_away_is_refused(self, admin_client, settings):
        settings.WEEKLY_REPORT_OPENAI_API_KEY = ""
        body = {"week_start": "2026-12-21"}
        assert (
            admin_client.post(f"{URL}generate/", body, format="json").status_code == 201
        )
        assert (
            admin_client.post(f"{URL}generate/", body, format="json").status_code == 429
        )
        WeeklyReport.objects.update(updated_at=timezone.now() - timedelta(minutes=11))
        assert (
            admin_client.post(
                f"{URL}generate/", {**body, "language": "vi"}, format="json"
            ).status_code
            == 201
        )
        assert WeeklyReport.objects.get().language == "vi"


@pytest.mark.django_db
class TestEmailAndSchedule:
    def test_email_goes_to_admins_only_once(
        self, org_a, admin_profile, user_profile, week_data
    ):
        report = generate(org_a, MONDAY, llm=ScriptedLLM("x", "y"))
        assert email_report(report) is True
        assert [m.to for m in mail.outbox] == [[admin_profile.user.email]]
        assert "New leads: 3" in mail.outbox[0].body
        assert email_report(report) is False
        assert len(mail.outbox) == 1

    def test_a_failed_send_can_be_retried(self, org_a, admin_profile, monkeypatch):
        report = generate(org_a, MONDAY, llm=ScriptedLLM("x", "y"))

        def boom(self, *args, **kwargs):
            raise ConnectionError("smtp down")

        monkeypatch.setattr("django.core.mail.EmailMultiAlternatives.send", boom)
        assert email_report(report) is False
        report.refresh_from_db()
        assert report.emailed_at is None

    def test_sent_on_monday_morning_in_org_time_once(
        self, org_a, admin_profile, settings
    ):
        settings.WEEKLY_REPORT_OPENAI_API_KEY = ""
        monday_9am = at(date(2026, 12, 28), hour=9)
        assert send_weekly_reports(at(date(2026, 12, 28), hour=14)) == (
            0,
            0,
        )  # Monday afternoon
        assert send_weekly_reports(at(date(2026, 12, 29), hour=9)) == (0, 0)  # Tuesday
        assert send_weekly_reports(monday_9am) == (1, 0)
        assert send_weekly_reports(monday_9am + timedelta(hours=1)) == (0, 0)
        report = WeeklyReport.objects.get(org=org_a)
        assert report.week_start == MONDAY and report.emailed_at is not None
        assert len(mail.outbox) == 1

    def test_morning_follows_the_org_timezone(self, org_a, admin_profile, settings):
        settings.WEEKLY_REPORT_OPENAI_API_KEY = ""
        org_a.timezone = "Asia/Ho_Chi_Minh"  # UTC+7
        org_a.save()
        assert send_weekly_reports(at(date(2026, 12, 28), hour=9)) == (
            0,
            0,
        )  # 16:00 in Hanoi
        assert send_weekly_reports(at(date(2026, 12, 28), hour=2)) == (
            1,
            0,
        )  # 09:00 in Hanoi

    def test_orgs_without_admin_email_get_nothing(self, org_a, regular_user, settings):
        settings.WEEKLY_REPORT_OPENAI_API_KEY = ""
        Profile.objects.create(
            user=regular_user, org=org_a, role="USER", is_active=True
        )
        assert send_weekly_reports(at(date(2026, 12, 28), hour=9)) == (0, 0)
        assert WeeklyReport.objects.get(org=org_a).emailed_at is None
        assert mail.outbox == []
