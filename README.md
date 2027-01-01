# LCRM

A self-hosted, multi-tenant CRM built with Django REST Framework, SvelteKit and Flutter.

> **About this fork.** LCRM is a fork of [BottleCRM / Django-CRM](https://github.com/Django-CRM/Django-CRM) (MIT).
> It adds the AI weekly report described below, a blue LCRM theme and logo on web and mobile, and removes
> Google Analytics and Firebase (no Crashlytics, no push) from the clients.

## Fork addition: AI weekly report

Every Monday morning (8 to 10 AM in each org's timezone) the org's admins get an email summarising last week,
and admins can list, read or regenerate reports through the API.

- **Exact numbers first** (`backend/weekly_reports/metrics.py`): new leads and their top sources, leads with no
  contact for 7 days, interactions by kind, call connect rate, deals won and lost, overdue tasks, activity per
  member, each compared with the week before. Sections follow the org's enabled modules.
- **Written summary** (`backend/weekly_reports/narrative.py`): an OpenAI model writes a headline, highlights,
  risks and next steps in English or Vietnamese. Member names are replaced with M1, M2, ... before anything is
  sent, and no lead, contact or message content is sent. The answer must be JSON in a fixed shape (one retry),
  and any sentence quoting a number that is not in the metrics is dropped and listed in `warnings`.
  Without `OPENAI_API_KEY`, or when the model fails, fixed rules write the summary.
- **API** (admin only, `IsOrgAdmin`, org-scoped, another org's id answers 404):
  `GET /api/weekly-reports/`, `GET /api/weekly-reports/<id>/`,
  `POST /api/weekly-reports/generate/` with optional `week_start` (a finished Monday) and `language` (`en` or `vi`).
  Regenerating the same week within 10 minutes answers 429, so a double click does not pay for two model calls.
- **Schedule**: `weekly_reports.tasks.send_weekly_reports` runs hourly from Celery beat; each week is emailed once,
  claimed before sending so two workers cannot both send it, and a failed send is retried on the next run.
- **Tenancy**: the `weekly_report` table is in `ORG_SCOPED_TABLES` with its RLS policy created in the migration.
- **Settings**: `OPENAI_API_KEY`, `WEEKLY_REPORT_MODEL` (default `gpt-4o-mini`).
- **Tests**: `uv run pytest weekly_reports --no-cov` (23 tests: metrics per week and org timezone, tenant
  isolation, name masking, invented-number filtering, retries and fallbacks, roles, cooldown, email once, schedule).

![Python](https://img.shields.io/badge/python-3.12+-green.svg)
![Django](https://img.shields.io/badge/django-6.x-green.svg)
![SvelteKit](https://img.shields.io/badge/sveltekit-3.x-orange.svg)
![Svelte](https://img.shields.io/badge/svelte-5-orange.svg)
![Flutter](https://img.shields.io/badge/flutter-3.44+-blue.svg)

**LCRM covers the customer lifecycle**: leads, accounts, contacts, opportunities, support
tickets, tasks and invoices, through a SvelteKit web app, a Flutter mobile app and a documented
REST API sharing one Django backend. PostgreSQL Row-Level Security isolates each organization's
data at the database layer, so one deployment can serve one company or many tenants.

- **Multi-tenant by design**: tenant isolation is enforced in the database, not only in application code.
- **Agent-ready REST API**: a personal access token lets an AI agent search, create and update records
  as you, with your role, org and permissions. An OpenAPI schema ships with it.
- **Web, mobile and API**: one Django REST backend behind a Svelte 5 web app and a Flutter app for iOS
  and Android.
- **Support tooling**: a helpdesk with SLA timers, approvals, escalations, macros and a knowledge base.

## Quick start

```bash
git clone https://github.com/long1511/LCRM.git
cd LCRM
docker compose up --build
```

Frontend at http://localhost:5181, API and Swagger UI at http://localhost:8000/swagger-ui/. See
the [Docker quick start guide](docs/getting-started/docker-quick-start.md) for the default admin
login, loading demo data, and what each service does.

That is a development setup. To run LCRM on a server, with HTTPS and automatic certificates,
follow [Production with Docker](docs/self-hosting/docker-production.md).

## Documentation

The documentation (setup, self-hosting, architecture, the REST API and contributing) lives in
[`docs/`](docs/) and builds with MkDocs Material (`mkdocs serve`). Starting points:

- **[Getting started](docs/getting-started/docker-quick-start.md)**: Docker and manual setup, first sign-in, demo data.
- **[Self-hosting](docs/self-hosting/requirements.md)**: requirements, production deployment, PostgreSQL and Row-Level Security, backups, security hardening.
- **[API reference](docs/api/conventions.md)**: authentication, conventions, and every documented endpoint.
- **[Contributing](docs/contributing/development-setup.md)**: local development setup, testing, code style, and how to open a pull request.

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) has the setup instructions and the checks to run. Report bugs
and ideas in [GitHub Issues](https://github.com/long1511/LCRM/issues), and security problems
privately as [SECURITY.md](SECURITY.md) describes.

## License

MIT, as the upstream project. LCRM builds on the work of the
[BottleCRM contributors](https://github.com/Django-CRM/Django-CRM/graphs/contributors).
