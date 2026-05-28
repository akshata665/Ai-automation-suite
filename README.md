# Imperion AI Automation Suite

Advanced Round 2 assessment project for Imperion Data Systems Pvt. Ltd.

This is a client-ready SME automation platform that connects lead capture, workflow automation, CRM sync, scheduling, notifications, queue-style execution, analytics, monitoring, audit logs, and rollback-safe workflow changes.

## Requirement Coverage

- Client workspace support with separate settings, workflows, integrations, dashboards, and webhook keys
- Integration layer for Gmail/SMTP, Sheets, Calendar, CRM, WhatsApp Cloud API, generic Webhooks, and Slack alerts
- Workflow builder with trigger, condition, action, and follow-up stages
- Automation engine with queue jobs, retries, scheduled follow-ups, failure handling, and background worker execution
- Analytics dashboard for leads, workflow runs, conversion status, response time, queue size, failures, and AI usage
- Admin panel for workflow logs, client settings, integration events, trigger history, audit logs, and rollback snapshots
- Reliability layer with structured audit logs, safe workflow version rollback, replayable trigger history, retry tracking, and sandbox fallbacks
- Docker, environment config, local database, and deployment instructions
- AI-assisted workflow generation using Groq when `GROQ_API_KEY` is configured

## Quick Start

```powershell
copy .env.example .env
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python scripts\seed_demo.py
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8010
```

Open:

```text
http://localhost:8010
```

Default login:

```text
Email: admin@imperion.local
Password: admin12345
```

## Optional Groq Setup

The app works without paid APIs. If you have a free Groq key, add it to `.env`:

```text
GROQ_API_KEY=your_groq_key_here
GROQ_MODEL=llama-3.3-70b-versatile
```

Groq is only used for AI-assisted workflow generation. The automation engine, integrations, queue, dashboard, and workflows run without it.

## Docker Run

```powershell
copy .env.example .env
docker compose up --build
```

Open `http://localhost:8010`.

## Demo Flow

1. Sign in with the default admin account.
2. Open Overview to show workspace-level analytics.
3. Open Client Settings to show separate workspace configuration and webhook key.
4. Open Workflow Builder and create a workflow with trigger, condition, actions, and follow-up.
5. Use AI Assisted Builder to generate another workflow.
6. Open Leads and capture a lead.
7. Use Simulate Webhook Lead to prove external lead intake.
8. Open Queue and process queued jobs.
9. Open Integrations to show Gmail, Sheets, Calendar, CRM, WhatsApp, Webhook, and Slack events.
10. Open Runs and Audit to show monitoring, trigger history, retries, and safe update logs.

## Webhook Lead Intake

Use the workspace webhook endpoint shown in Client Settings:

```text
POST /api/webhooks/{workspace_api_key}/lead
```

Example body:

```json
{
  "name": "Arjun Mehta",
  "email": "arjun@example.com",
  "phone": "+919999888877",
  "company": "Metro Fitness",
  "source": "website_form",
  "budget": "₹1,20,000",
  "timeline": "urgent demo this week"
}
```

## API Highlights

- `POST /api/auth/login`
- `GET /api/workspaces`
- `GET /api/workspace`
- `PUT /api/workspace/settings`
- `POST /api/leads`
- `POST /api/webhooks/{api_key}/lead`
- `POST /api/workflows`
- `POST /api/workflows/ai-generate`
- `POST /api/workflows/{workflow_id}/run`
- `POST /api/workflows/{workflow_id}/rollback/{version}`
- `GET /api/queue`
- `POST /api/queue/process`
- `GET /api/runs`
- `GET /api/integrations/events`
- `POST /api/integrations/test/{provider}`
- `GET /api/analytics/summary`
- `GET /api/audit`

Swagger docs:

```text
http://localhost:8010/docs
```

## Deployment

### Render

1. Push this folder to GitHub.
2. Create a new Render Web Service.
3. Select Docker runtime.
4. Add variables from `.env.example`.
5. Add a persistent disk mounted at `/app/data`.
6. Deploy.

### Railway

1. Create a Railway project from GitHub.
2. Use Dockerfile deployment.
3. Add environment variables.
4. Add a volume mounted at `/app/data`.
5. Deploy.

### Fly.io

```powershell
fly launch
fly volumes create imperion_data --size 1
fly secrets set JWT_SECRET=replace-with-a-long-random-secret GROQ_API_KEY=your_groq_key_here
fly deploy
```

Mount the volume at `/app/data`.

## Integration Notes

- Gmail supports SMTP when configured; otherwise emails are written to `data/outbox`.
- Sheets sync writes CSV files and can also call an Apps Script/webhook URL.
- Calendar creates `.ics` files and can also call a calendar webhook.
- CRM sync writes JSONL and can call a CRM webhook.
- WhatsApp supports Meta Cloud API settings, with sandbox file output by default.
- Slack and generic webhooks are available when webhook URLs are configured.
- These sandbox modes make the project fully demonstrable without paid services.

## Architecture

```text
FastAPI
  app/api/routes.py          HTTP API, auth, workspace routing
  app/services/workflows.py  workflow builder, queue, scheduler, retries, rollback
  app/services/integrations.py Gmail, Sheets, Calendar, CRM, WhatsApp, Webhook, Slack adapters
  app/services/ai.py         Groq workflow generator with local fallback
  app/services/audit.py      audit and monitoring logs
  app/db.py                  SQLite schema and persistence
static/                      operational dashboard
data/                        SQLite DB, outbox, exports, calendar files
```

## Assumptions

- SQLite is used for fast assessment deployment. PostgreSQL can replace it in production.
- Background worker runs inside the FastAPI process for a compact MVP.
- External integrations use sandbox outputs until real credentials or webhook URLs are added.
- Groq is optional and not required for core automation.

