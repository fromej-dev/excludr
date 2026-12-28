# Excludr

Excludr is a systematic review screening tool that helps researchers evaluate full-text articles against inclusion and exclusion criteria. It uses an AI agent (powered by pydantic-ai) to assist with screening decisions, reducing the manual burden of systematic reviews.

## What It Does

In a systematic review, researchers must screen hundreds or thousands of articles to determine which ones meet their study criteria. This is time-consuming and error-prone. Excludr streamlines this process by:

- Letting researchers define structured **inclusion/exclusion criteria** with codes, descriptions, and rationale
- Importing articles from **RIS** and **PubMed** formats
- Using an **AI screening agent** to evaluate full-text articles against each criterion, producing confidence scores and reasoning
- Supporting **human review** alongside AI decisions, with the ability to override
- **Prioritized screening** (optional): the title/abstract queue is ordered by a local relevance model that learns from your decisions (no AI calls, no cost), with an optional stopping rule ("stop after N consecutive excludes") whose closed records are reported separately in PRISMA, the methods text and exports
- Tracking each article through a screening pipeline from import to final decision

The primary focus is on **full-text review** — the stage where researchers assess complete articles rather than just titles and abstracts.

## Screening Pipeline

```
imported → screening → awaiting_full_text → full_text_retrieved → included / excluded
```

Each screening decision records:
- The decision (include / exclude / uncertain)
- The source (AI agent or human reviewer)
- Per-criterion evaluations
- Confidence score and reasoning

## Tech Stack

| Component | Technology |
|---|---|
| Backend | FastAPI |
| ORM | SQLModel (SQLAlchemy + Pydantic) |
| AI Agent | pydantic-ai |
| Migrations | Alembic |
| Background work / workflows | Prefect |
| Frontend | Vue 3 (in progress) |
| Database | PostgreSQL |

## Getting Started

### Prerequisites

- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- Docker and Docker Compose (for PostgreSQL and the Prefect server)

### Setup

```bash
# Start database and services (add --build to also run the API container;
# it needs SECRET_KEY set in your environment)
docker-compose up -d postgres prefect-server

# Install dependencies
uv sync

# Run migrations
uv run alembic upgrade head

# Sign-in codes go to this file instead of being emailed (put it in .env);
# follow it with: tail -f outbox.jsonl
export EMAIL_DEV_OUTBOX=outbox.jsonl

# Start the dev server
uv run uvicorn app.main:app --reload
```

### Running Tests

```bash
uv run pytest
```

### Linting

```bash
ruff check --fix .
ruff format .
```

## Signing in (email codes)

There are no passwords: people sign in, sign up and change their address with a 6-digit code
sent by email through [Resend](https://resend.com). **Without a working email setup nobody can
sign in**, so set this up before deploying:

| Variable | Purpose |
|---|---|
| `RESEND_API_KEY` | Resend API key; "sending access" is enough |
| `EMAIL_FROM` | Sender, default `Excludr <noreply@excludr.nl>`; its domain must be verified in Resend |
| `PUBLIC_APP_URL` | Public URL of the app, for the sign-up link in emails |
| `EMAIL_DEV_OUTBOX` | Development only: write emails to this file instead of sending them |

A code expires after 10 minutes, works once and allows 5 attempts, and only in the browser that
asked for it. An address gets at most 5 codes an hour and 20 a day. The sign-in page never says
whether an address has an account. Sessions last 30 days after the last use.

If someone's address has a typo or no longer works, correct it from the command line:

```bash
python -m app.cli change-email old@example.com new@example.com
```

## Billing (review passes)

Billing is off by default, so development and self-hosted installs have no limits.
To sell review passes, turn it on with these environment variables:

| Variable | Purpose |
|---|---|
| `BILLING_ENABLED=true` | Enforce the free allowance, passes and read-only expiry |
| `STRIPE_SECRET_KEY` | Restricted Stripe API key (`rk_test_...` until going live); it only needs write access to Checkout Sessions |
| `STRIPE_WEBHOOK_SECRET` | Signing secret of the webhook endpoint (`whsec_...`) |
| `PUBLIC_APP_URL` | Public URL of the app; Stripe returns the browser here after payment |
| `STRIPE_AUTOMATIC_TAX=true` | Optional; needs Stripe Tax set up in the Stripe dashboard first |
| `VITE_CONTACT_EMAIL` | Optional, at frontend build time; shows contact links on the home page |
| `VITE_COMPANY_NAME`, `VITE_KVK_NUMBER`, `VITE_SUPPORT_URL` | Optional, at frontend build time; company details in the public footer. Stripe requires the KVK number and two ways to get in touch for iDEAL |

**Before Stripe is set up**, `BILLING_ENABLED=true` alone already enforces the free
allowance, passes and read-only expiry. Owners then see the pass prices and a "Contact us"
link (set `VITE_CONTACT_EMAIL`) instead of buy buttons, and an admin grants passes in the
admin area. Adding the Stripe keys later switches the buttons on.

In Stripe, add a webhook endpoint at `<PUBLIC_APP_URL>/api/v1/billing/webhook` for the
events `checkout.session.completed`, `checkout.session.async_payment_succeeded`,
`checkout.session.async_payment_failed`, `charge.refunded`, `charge.dispute.created` and
`charge.dispute.closed`.
No products need to be created in Stripe: prices come from
`app/features/billing/plans.py`, which also feeds the home page.

**VAT:** prices include VAT, and buyers can enter their VAT number at checkout. Before setting
`STRIPE_AUTOMATIC_TAX=true`, set your business address, a preset product tax code and your
Dutch VAT registration under Tax in the Stripe dashboard: without a registration Stripe
silently calculates no VAT. Add your own VAT number to invoices in the dashboard's invoice
settings.

For local testing, the Stripe CLI can forward events:
`stripe listen --forward-to localhost:8000/api/v1/billing/webhook`.

Refunds are made in the Stripe dashboard (that is what `charge.refunded` is for):
a full refund of a project's latest payment undoes that payment (a new pass goes back to
the free tier, an upgrade back to the previous tier). Partial refunds, and refunds of older
payments, are recorded but leave the pass alone; adjust it in the admin area if needed.

Checkout links expire after about 30 minutes. A payment that no longer fits the project (its
pass expired or changed since checkout started, or the project is gone) is recorded as **Needs
review** and gives no pass: refund it in Stripe, or change the pass in the admin area.
A disputed payment keeps its pass until the dispute is lost, which then counts as a refund.

## Admin area

Superusers get an **Admin** link in the app (`/admin`): headline numbers, users
(search, deactivate, admin rights), projects with their plans (grant, extend, change
the limit, end early) and payments with links to the Stripe dashboard. Plan changes
are written to the project's audit log.

Make the first admin from the command line (the account must be registered first):

```bash
python -m app.cli make-admin you@example.com
python -m app.cli make-admin you@example.com --revoke
```

## Prioritized screening

Owners can switch on **prioritized screening** in the project settings. The title/abstract queue
is then sorted by predicted relevance: a small local model (TF-IDF + logistic regression, no LLM)
is retrained in the background from the reviewers' title/abstract decisions, so likely includes come
first. Until there are both includes and excludes it ranks by similarity to the review question and
the inclusion criteria; an optional random start (`ranking_min_random`) gives the model unbiased
first labels. With dual screening both reviewers see the same order and still decide blind.

The optional **stopping rule** ("stop after N consecutive excludes", default 100) shows progress in
the screening view. When it is met the owner can close the records nobody has screened. They get the
status "Not screened (stopping rule)": they are not counted as human excludes, appear in PRISMA as
"marked as ineligible by automation tools", in the suggested methods sentence and in the CSV/RIS
export, and the owner can reopen them. Records with a vote, an uncertain vote or a conflict stay
open. The rule is a heuristic, not a guarantee that all relevant records were found; report it as
such (the methods sentence helps).

| Variable | Purpose |
|---|---|
| `RANKING_AUTO_RETRAIN=false` | Optional; stop retraining the ranking in the background (owners can still click "Re-rank now") |

## Project Structure

```
app/
  core/           # Config, database, API router, Prefect config
  features/
    auth/         # JWT authentication
    users/        # User management
    projects/     # Review projects, article import (RIS/PubMed)
    research/     # Articles, AI screening agent
    criteria/     # Inclusion/exclusion criteria
    screening/    # Screening decisions (AI + human), relevance ranking, stopping rule
```

Each feature module follows a consistent pattern: `models.py`, `routers.py`, `services.py`, and optionally `schemas.py` and `flows.py` (Prefect).
