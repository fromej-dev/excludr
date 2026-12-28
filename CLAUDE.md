# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Git Workflow

**Always follow this workflow for any task:**

1. **Create a feature branch** before starting work:
   ```bash
   git checkout -b feature/<short-description>
   # Examples: feature/screening-agent, feature/criteria-crud, fix/auth-bug
   ```

2. **Commit frequently** with clear messages describing changes

3. **Create a pull request** when the task is complete:
   ```bash
   git push -u origin <branch-name>
   gh pr create --title "Description" --body "Summary of changes"
   ```

4. **Never commit directly to master/main** - always use feature branches

## Project Overview

Excludr is a **systematic review screening tool** for researchers. In a systematic review, researchers must screen large numbers of articles against predefined inclusion and exclusion criteria. Excludr focuses on the **full-text review stage**, using a **pydantic-ai agent** to assist with screening decisions.

### Core Workflow

1. A researcher creates a **project** with a review question
2. They import articles (RIS or PubMed format)
3. They define **inclusion/exclusion criteria** (e.g., I1, E1) with descriptions and rationale
4. Articles are screened against criteria — either by the **AI screening agent** or by **human reviewers**
5. The AI agent evaluates each article's full text, produces per-criterion assessments with confidence scores and reasoning, and recommends include/exclude/uncertain
6. Human reviewers can review AI decisions, override them, or screen independently
7. Articles reach a final decision: **included** or **excluded**

### Key Concepts

- **Article pipeline**: `imported → screening → awaiting_full_text → full_text_retrieved → included/excluded`
- **Screening stages**: `title_abstract` | `full_text` | `completed`
- **Full-text retrieval**: starts automatically (background, `trigger="auto"`, quiet websocket messages marked `auto`) when a human decision, conflict resolution or a `required_reviewers` change moves articles to `awaiting_full_text` (`schedule_auto_retrieval` in `research/flows.py`; off with `FULLTEXT_AUTO_RETRIEVAL=false`, and off in tests via the autouse `no_external_lookups` fixture). Owners can also trigger `POST /projects/{id}/articles/retrieve-fulltext` (bulk, Prefect flow `retrieve_fulltext_flow`) or `.../{aid}/retrieve-fulltext` (single). `app/features/research/fulltext_retrieval.py` tries Unpaywall (needs `UNPAYWALL_EMAIL`), the PubMed Central PDF from the PMC Cloud Service bucket (`pmc-oa-opendata` on S3, via the version's metadata JSON; the old PMC OA web service was retired in August 2026), then Europe PMC full-text XML (text only, no PDF). The PMCID comes from the article, Unpaywall's PMC landing pages, or the NCBI ID converter (PMID if numeric, then DOI). The source is stored in `Article.full_text_source` (`unpaywall|pmc|europepmc|manual`); failures stay in `awaiting_full_text` with `full_text_retrieval_error`. Tests must mock HTTP (`httpx.MockTransport`, see `tests/features/research/fulltext_helpers.py`), never the network.
- **Skipping title/abstract**: for records already screened at title/abstract elsewhere (Rayyan, Covidence...). Upload with the `title_abstract_screened=true` form field (RIS and PubMed; `ImportBatch.title_abstract_screened`) or have the owner call `POST /projects/{id}/articles/skip-title-abstract` (optional `article_ids`, audit `articles.title_abstract_skipped`). `skip_title_abstract` (`research/services.py`) moves only articles still at title/abstract (on import also existing duplicates) to `awaiting_full_text` (`full_text_retrieved` if they have a full text), sets `Article.title_abstract_skipped` and auto-retrieval starts. Stats count them in `title_abstract_skipped`; PRISMA leaves them out of `records_screened` and reports `records_screened_elsewhere`.
- **Bulk PDF upload**: owners drop many PDFs on `/projects/{id}/articles/upload-pdfs`. `POST .../articles/fulltext/bulk/match` stages them in `<pdf_storage_path>/staging/<project_id>/` (expire after 24 h) and proposes an article per file (`app/features/research/pdf_matching.py`: article id in the file name, then DOI/PMID/PMCID in the PDF metadata, file name or first pages, then the title, confirmed by first author and year). Nothing is attached until `POST .../fulltext/bulk/confirm` (`attach` with optional `replace`, `discard`); attached files get `full_text_source=manual`.
- **Prioritized screening**: owner setting (`Project.prioritized_screening`, off by default; `stop_after_consecutive_excludes` default 100, null = no stopping rule; `ranking_min_random` default 0; audit `project.screening_rule_updated`) that serves the title/abstract queue by predicted relevance (full text unchanged, no LLM calls, no billing). `screening/ranking.py`: TF-IDF + class-balanced logistic regression writes `Article.relevance_score` and logs a `RankingRun` (similarity, then seeded random, until there is an include and an exclude); labels are settled human outcomes or a strict majority of votes, and with dual screening unsettled votes are dropped so reviewers stay blind. `schedule_rerank` (background, no-op unless prioritized) runs after human T/A decisions and resolutions, imports, `start-screening` and a `required_reviewers` change (throttled by `should_retrain`), and forced after enabling prioritization or `reopen-not-screened`; `RANKING_AUTO_RETRAIN=false` disables all of these (tests: autouse `no_auto_ranking`), only the owner's `POST .../screening/rerank` always runs. `screening/queue.py` (`GET /screening/next`, `GET /articles?pending_for_me=true`) reports `queue_order`: `id` | `random_start` | `ranked`. `screening/stopping.py`: the streak of settled human T/A excludes since the last include/uncertain/conflict, counted from `counting_since`; `POST .../apply-stopping-rule` (owner, 409 unless met or `force` with `reason`; audit `screening.stopping_rule_applied`) closes only records with no human T/A vote (`Article.not_screened_stopping_rule`, no `ScreeningDecision`; others are `left_open`), `POST .../reopen-not-screened` undoes it (audit `screening.stopping_rule_reverted`). Closed records reject human and AI decisions and `screen-ai` (409); the batch AI flow skips them. Reporting: `ScreeningStats.not_screened_stopping_rule`, PRISMA `marked_ineligible_by_automation` and `screening_method` (`reporting/methods.py`), export reason "Not screened (stopping rule)" and a `relevance_score` column. A heuristic, not proof of recall. `Project.stopping_rule_type` is `consecutive` (default; the threshold above) or `statistical`: the owner sets `recall_target` (0.80-0.99, default 0.95) and `stopping_alpha` (0.001-0.20, default 0.05) and the rule is met when the hypergeometric recall test of Callaghan & Müller-Hansen 2020 (ranked quasi-sampling, `recall_test` in `stopping.py`, needs scipy) gives p < alpha over the records settled since `counting_since` (never met before the first include; `force` still works); only imports that add new records to title/abstract screening (not duplicates-only or `title_abstract_screened`) restart that window.
- **Abstracts on import**: come from the file (RIS `AB`, or `N2` as fallback; MEDLINE `AB`). Missing ones are fetched from PubMed efetch: every PubMed CSV row, and RIS records with a PMID (`AN` as `123` or `PMID: 123`; other accession numbers are not stored as `pmid`; the PMCID is read from `C2`, `N1` or a PMC link in `UR`) — RIS records are only filled when the PubMed record's DOI (or, without one, normalized title) matches, because `AN` is not always a PMID. Tests get a 503 from PubMed unless they patch `PubMedService._client`.
- **Decision sources**: `ai_agent` | `human`
- **Criteria types**: `inclusion` | `exclusion` — each with a code, description, and rationale
- **Roles**: `owner` | `reviewer` | `viewer` per project (`ProjectMember`); enforced with `require_project_role(min_role)` from `app/features/projects/permissions.py` (viewer reads, reviewer also decides + runs AI, owner does everything else)
- **Dual screening & conflicts**: `Project.required_reviewers` (1 or 2). Each reviewer's latest human decision per article/stage counts; an article advances only when the required reviewers have decided and agree, otherwise it is *in conflict* (computed, no status value) and the owner resolves it (`is_resolution` decision). AI decisions never count as reviewers.
- **Billing (review passes)**: off unless `BILLING_ENABLED`. Projects without a `ProjectPlan` share a free allowance per owner account; a pass (`app/features/billing/plans.py`) is a one-off Stripe Checkout payment per project, valid 12 months. Usage = distinct articles with an AI decision per stage (re-screens are free). Limits are enforced in `run-ai`, `screen-ai` and the batch flow (402); an expired pass makes reviewer/owner writes return 402 via `require_project_role` (`allow_read_only=True` exempts e.g. delete and checkout). Stripe calls go through `billing/stripe_client.py` (httpx); tests mock it with `httpx.MockTransport`. Checkouts expire after ~30 minutes; the webhook checks the payment against the project's current plan (`_review_reason`) and always records it: a mismatch gets `Payment.status=needs_review`, `applied=False` and changes no plan. Refunds and lost disputes undo only the latest applied payment. A refund that arrives before its payment returns 409 so Stripe resends it.
- **AI usage (tokens & cost)**: every AI run writes one `AIUsage` row (`app/features/ai_usage/`), failed runs included: tokens from the run's captured messages (`capture_run_messages`, so output retries count), estimated USD cost stored at run time (`AI_MODEL_PRICES` per model, else pydantic-ai's built-in price table, else null), `activity` (`screening_single|screening_batch|screening_lookahead`), stage, model, project, article, decision and the user who started it. Rows outlive deleted projects/articles/users (links set to null). Admins report on it at `GET /admin/ai-usage?group_by=activity|stage|article|user|project|model|day|month` (filters: `start`/`end` dates, `project_id`, `user_id`, `activity`, `stage`, `model`), `GET /admin/ai-usage/export` (CSV; per run without `group_by`), and the `/admin/ai-usage` page. New AI calls must pass through `ai_usage.add_usage`.
- **Sign-in (email codes, no passwords)**: `POST /auth/code` or `/auth/register` emails a 6-digit code and returns a `challenge_id`; `POST /auth/token` with both returns the tokens and, on sign-up, creates the account. `app/features/auth/codes.py` (`EmailCode`: keyed hash, 10 min, single use, 5 attempts, 5 codes/hour and 20/day per address). Responses must stay identical for known, unknown and deactivated addresses: requests that send no code still store a row. Emails go out in a background task via Resend (`app/core/email.py`, httpx) to the stored address, and never contain text a visitor typed (`auth/emails.py`). `RESEND_API_KEY` unset = 503 and nobody can sign in; `EMAIL_DEV_OUTBOX=<file>` writes emails to a file instead (development, browser tests via `frontend/e2e/mail.ts`). Tests: autouse `mailbox` fixture catches all email, `sign_in(email, name=None)` signs in or up.
- **Account**: `/account` page. `PATCH /users/me` (name). `POST /users/me/email` emails a code to the new address, `POST /users/me/email/confirm` switches to it, notifies the old address and returns a new token pair because tokens name the email. `python -m app.cli change-email old new` corrects an address for someone who cannot receive codes. `GET /billing/account` gives the free allowance and each owned project's pass, AI usage and what can be bought (`purchase`: `new|upgrade|renewal|null`). Every "buy a pass" link (account page, project sidebar, `AllowanceBanner`) goes to the plan card at `/projects/{id}#plan` via `planLocation` in `stores/billing.ts`.
- **Reporting & audit**: PRISMA counts (from `ImportBatch` + decisions), CSV/RIS export, agreement stats (Cohen's kappa), and an append-only `AuditEvent` log

### Tech Stack

- **FastAPI** — web framework
- **SQLModel** — ORM (SQLAlchemy + Pydantic)
- **pydantic-ai** — AI screening agent
- **Alembic** — database migrations
- **Prefect** — workflow orchestration (file parsing, batch AI screening)
- **Vue 3** — frontend (in progress)

## Common Commands

### Development Server
```bash
uvicorn app.main:app --reload
```

### Tests
```bash
# Run all tests with coverage
pytest

# Run a single test file
pytest tests/features/projects/test_upload.py

# Run a specific test
pytest tests/features/projects/test_upload.py::test_function_name -v
```

### Linting and Formatting
```bash
# Lint and auto-fix
ruff check --fix .

# Format code
ruff format .
```

### Homepage Screenshots
```bash
# Seeds a fictional demo review on a fresh database and rewrites frontend/src/assets/screenshots/
cd frontend && npm run screenshots
```
Re-run after UI changes to the screening, conflicts or reports pages; never capture real project data.

### Database Migrations
```bash
# Create a new migration
alembic revision --autogenerate -m "description"

# Run migrations
alembic upgrade head
```

### Prefect
```bash
# Flows run in-process by default; start a Prefect server (UI on :4200) if wanted
prefect server start
```

### Docker Services
```bash
# Start PostgreSQL, Prefect server and the API (needs SECRET_KEY set)
docker-compose up -d
```

## Architecture

### Application Structure
- `app/main.py` - FastAPI app entry point
- `app/core/` - Core infrastructure (config, database, API router, Prefect config)
- `app/features/` - Feature modules (auth, users, projects, research, criteria, screening)

### Feature Module Pattern
Each feature in `app/features/` follows this structure:
- `models.py` - SQLModel database models
- `routers.py` - FastAPI route handlers
- `services.py` - Business logic
- `flows.py` - Prefect flows/tasks for background work (if applicable)
- `schemas.py` - Pydantic schemas for request/response (if applicable)

### Database
- SQLModel (SQLAlchemy + Pydantic) for ORM
- Models are imported in `app/core/database.py` for Alembic detection
- Use `SessionDep` type annotation for dependency injection in routes

### Background Tasks
- Prefect flows and tasks, defined in feature `flows.py` files
- `get_prefect_session()` (`app/core/prefect_config.py`) gives tasks a database session
- Flows that run inside the API process (e.g. batch AI screening) open their own `Session(engine)`; pass only primitive ids into flows

### Configuration
- Environment variables via `.env` file
- Settings defined in `app/core/config.py` using pydantic-settings
- Access settings via `get_settings()` (cached with `@lru_cache`)
- Optional env vars with a default: `FULLTEXT_AUTO_RETRIEVAL`, `RANKING_AUTO_RETRAIN` (both `true`; set `false` to stop background full-text retrieval / relevance retraining), `UNPAYWALL_EMAIL`, email and billing keys (see README)

### Testing
- pytest with fixtures in `tests/conftest.py`
- In-memory SQLite database with transaction rollback per test
- Prefect flows run synchronously in tests; tests monkeypatch `get_prefect_session` to reuse the test session
- Key fixtures: `client`, `session`, `auth_client`, `admin_client`, `a_user`, `a_project`, `auth_as`
- Autouse fixtures keep tests hermetic: `mailbox` (no email is sent), `no_external_lookups` (no PubMed/full-text network or auto-retrieval) and `no_auto_ranking` (no background ranking; see Prioritized screening)

### API Routes
- All routes prefixed with `/api/v1` (configurable via `api_prefix` setting)
- JWT authentication via Bearer token
