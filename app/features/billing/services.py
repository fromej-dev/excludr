"""Review passes: plan state, AI screening allowances and Stripe Checkout.

Usage is never stored as a counter: it is the number of distinct articles with an
AI decision at a stage, so re-screening an article (e.g. after criteria changed)
does not consume allowance again and the count cannot drift.

Everything here is a no-op while ``settings.billing_enabled`` is off, so
development, self-hosting and the existing tests run without limits.
"""

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import distinct, exists, func
from sqlmodel import Session, select

from app.core.config import get_settings
from app.features.audit import services as audit
from app.features.projects.models import Project
from app.features.research.models import Article
from app.features.screening.models import (
    DecisionSource,
    ScreeningDecision,
    ScreeningStage,
)
from app.features.users.models import User
from . import plans, stripe_client
from .models import Payment, PaymentStatus, PlanSource, ProjectPlan, StripeEvent

logger = logging.getLogger(__name__)

PASS_ACTIVATED = "billing.pass_activated"
PASS_UPGRADED = "billing.pass_upgraded"
PASS_EXTENDED = "billing.pass_extended"
PASS_GRANTED = "billing.pass_granted"
PASS_CHANGED = "billing.pass_changed"
PASS_REFUNDED = "billing.pass_refunded"
PAYMENT_REFUNDED = "billing.payment_refunded"
PAYMENT_NEEDS_REVIEW = "billing.payment_needs_review"
PAYMENT_FAILED = "billing.payment_failed"
PAYMENT_DISPUTED = "billing.payment_disputed"
DISPUTE_WON = "billing.dispute_won"
DISPUTE_LOST = "billing.dispute_lost"

# Stripe's minimum is 30 minutes; the margin covers clock drift. Short, because
# the price depends on the plan the project has when checkout starts.
CHECKOUT_LIFETIME_SECONDS = 31 * 60
# Tags this checkout flow in the Stripe dashboard
CHECKOUT_INTEGRATION_ID = "hosted_web_0001"


class BillingError(Exception):
    """A plan rule blocks the action (mapped to HTTP 402 by the routers)."""


class QuotaExceededError(BillingError):
    pass


class ReadOnlyProjectError(BillingError):
    pass


class PlanRequiredError(BillingError):
    pass


class EventNotReadyError(Exception):
    """An event refers to a payment not recorded yet; Stripe should send it again."""


READ_ONLY_MESSAGE = (
    "This review's pass has expired, so the project is read-only. "
    "Renew the pass to make changes; viewing and exports stay available."
)


def billing_enabled() -> bool:
    return get_settings().billing_enabled


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    """SQLite returns naive datetimes; they are stored as UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def get_plan(session: Session, project_id: int) -> Optional[ProjectPlan]:
    return session.exec(
        select(ProjectPlan).where(ProjectPlan.project_id == project_id)
    ).first()


def is_active(plan: Optional[ProjectPlan], now: Optional[datetime] = None) -> bool:
    return plan is not None and _aware(plan.expires_at) > (now or _now())


def is_read_only(session: Session, project: Project) -> bool:
    """True when the project's pass has expired (free projects never are)."""
    if not billing_enabled():
        return False
    plan = get_plan(session, project.id)
    return plan is not None and not is_active(plan)


def ensure_writable(session: Session, project: Project) -> None:
    if is_read_only(session, project):
        raise ReadOnlyProjectError(READ_ONLY_MESSAGE)


@dataclass(frozen=True)
class Allowance:
    stage: ScreeningStage
    used: int
    limit: int
    scope: str  # "project" (pass) or "account" (free, shared by unpaid projects)

    @property
    def remaining(self) -> int:
        return max(self.limit - self.used, 0)


def _count_ai_screened(
    session: Session, project_ids: list[int], stage: ScreeningStage
) -> int:
    if not project_ids:
        return 0
    return session.exec(
        select(func.count(distinct(ScreeningDecision.article_id)))
        .join(Article, Article.id == ScreeningDecision.article_id)
        .where(
            Article.project_id.in_(project_ids),
            ScreeningDecision.source == DecisionSource.ai_agent,
            ScreeningDecision.stage == stage,
        )
    ).one()


def _unpaid_project_ids(session: Session, owner_id: int) -> list[int]:
    has_plan = exists().where(ProjectPlan.project_id == Project.id)
    return list(
        session.exec(
            select(Project.id).where(Project.owner_id == owner_id, ~has_plan)
        ).all()
    )


def get_allowance(
    session: Session, project: Project, stage: ScreeningStage
) -> Allowance:
    """How many articles the AI may screen at ``stage``, and how many it has."""
    plan = get_plan(session, project.id)
    full_text = stage == ScreeningStage.full_text
    if plan is not None:
        limit = plan.fulltext_limit if full_text else plans.PASS_TITLE_ABSTRACT_LIMIT
        used = _count_ai_screened(session, [project.id], stage)
        return Allowance(stage, used, limit, "project")
    return free_allowance(session, project.owner_id, stage)


def free_allowance(session: Session, owner_id: int, stage: ScreeningStage) -> Allowance:
    """The free allowance shared by all of ``owner_id``'s projects without a pass."""
    full_text = stage == ScreeningStage.full_text
    limit = plans.FREE_FULLTEXT_LIMIT if full_text else plans.FREE_TITLE_ABSTRACT_LIMIT
    used = _count_ai_screened(session, _unpaid_project_ids(session, owner_id), stage)
    return Allowance(stage, used, limit, "account")


def _quota_message(allowance: Allowance) -> str:
    stage = (
        "full-text"
        if allowance.stage == ScreeningStage.full_text
        else ("title/abstract")
    )
    if allowance.scope == "account":
        return (
            f"Your free AI allowance of {allowance.limit} {stage} articles is used "
            "up. Get a review pass for this project to keep screening with AI."
        )
    return (
        f"This review pass covers AI screening of {allowance.limit} {stage} "
        "articles and they are used up. Upgrade the pass to screen more."
    )


def _already_ai_screened(
    session: Session, article_ids: list[int], stage: ScreeningStage
) -> set[int]:
    if not article_ids:
        return set()
    return set(
        session.exec(
            select(ScreeningDecision.article_id).where(
                ScreeningDecision.article_id.in_(article_ids),
                ScreeningDecision.source == DecisionSource.ai_agent,
                ScreeningDecision.stage == stage,
            )
        ).all()
    )


def check_can_ai_screen(session: Session, project: Project, article: Article) -> None:
    """Raise a :class:`BillingError` if the AI may not screen ``article`` now."""
    if not billing_enabled():
        return
    ensure_writable(session, project)
    stage = article.current_stage
    if article.id in _already_ai_screened(session, [article.id], stage):
        return  # re-screening is free
    allowance = get_allowance(session, project, stage)
    if allowance.remaining <= 0:
        raise QuotaExceededError(_quota_message(allowance))


def split_by_allowance(
    session: Session, project: Project, article_ids: list[int]
) -> tuple[list[int], int]:
    """Keep the articles the allowance covers, in order; return them and the
    number left out. Raises :class:`QuotaExceededError` if none fit."""
    if not billing_enabled() or not article_ids:
        return article_ids, 0
    ensure_writable(session, project)
    stages = dict(
        session.exec(
            select(Article.id, Article.current_stage).where(Article.id.in_(article_ids))
        ).all()
    )
    remaining: dict[ScreeningStage, int] = {}
    rescreens: set[int] = set()
    allowances: dict[ScreeningStage, Allowance] = {}
    for stage in set(stages.values()):
        ids = [i for i in article_ids if stages.get(i) == stage]
        rescreens |= _already_ai_screened(session, ids, stage)
        allowances[stage] = get_allowance(session, project, stage)
        remaining[stage] = allowances[stage].remaining
    kept: list[int] = []
    for article_id in article_ids:
        stage = stages.get(article_id)
        if stage is None:
            continue
        if article_id in rescreens:
            kept.append(article_id)
        elif remaining[stage] > 0:
            remaining[stage] -= 1
            kept.append(article_id)
    if not kept:
        exhausted = next(iter(allowances.values()))
        raise QuotaExceededError(_quota_message(exhausted))
    return kept, len(article_ids) - len(kept)


def ensure_dual_screening_allowed(session: Session, project: Project) -> None:
    if billing_enabled() and not is_active(get_plan(session, project.id)):
        raise PlanRequiredError(
            "Dual screening needs a review pass. Get one for this project first."
        )


# --- Status ------------------------------------------------------------------


def upgrade_options(session: Session, project: Project) -> list[dict[str, Any]]:
    """Tiers the owner can buy now, with the amount to pay for each."""
    return _options_for(get_plan(session, project.id))


def _options_for(plan: Optional[ProjectPlan]) -> list[dict[str, Any]]:
    if not is_active(plan):
        return [
            {
                "tier": t.code,
                "label": t.label,
                "fulltext_limit": t.fulltext_limit,
                "amount_cents": t.price_cents,
                "kind": "renewal" if plan else "new",
            }
            for t in plans.TIERS.values()
        ]
    current = plans.TIERS.get(plan.tier)
    if current is None:  # custom grants are changed by hand
        return []
    return [
        {
            "tier": t.code,
            "label": t.label,
            "fulltext_limit": t.fulltext_limit,
            "amount_cents": t.price_cents - current.price_cents,
            "kind": "upgrade",
        }
        for t in plans.TIERS.values()
        if t.fulltext_limit > plan.fulltext_limit
        and t.price_cents > current.price_cents
    ]


def _usage(allowance: Allowance) -> dict[str, Any]:
    return {"used": allowance.used, "limit": allowance.limit, "scope": allowance.scope}


def _plan_label(plan: Optional[ProjectPlan]) -> str:
    if plan is None:
        return "No review pass yet"
    tier = plans.TIERS.get(plan.tier)
    if tier is not None:
        return tier.label
    return f"Custom pass, up to {plan.fulltext_limit:,} full texts"


def get_status(session: Session, project: Project) -> dict[str, Any]:
    plan = get_plan(session, project.id)
    enabled = billing_enabled()
    return {
        "billing_enabled": enabled,
        "plan": plan.tier if plan else "free",
        "plan_label": _plan_label(plan),
        "active": is_active(plan),
        "read_only": enabled and plan is not None and not is_active(plan),
        "expires_at": _aware(plan.expires_at) if plan else None,
        "full_text": _usage(get_allowance(session, project, ScreeningStage.full_text)),
        "title_abstract": _usage(
            get_allowance(session, project, ScreeningStage.title_abstract)
        ),
        "dual_screening_allowed": not enabled or is_active(plan),
        "currency": plans.CURRENCY,
        "options": upgrade_options(session, project) if enabled else [],
        # Without Stripe keys passes are granted by an admin instead of bought here
        "online_payment": enabled and bool(get_settings().stripe_secret_key),
    }


def get_account_status(session: Session, user: User) -> dict[str, Any]:
    """The user's free allowance and the plan and AI usage of each project they own."""
    projects = session.exec(
        select(Project).where(Project.owner_id == user.id).order_by(Project.name)
    ).all()
    project_ids = [p.id for p in projects]
    project_plans = {
        p.project_id: p
        for p in session.exec(
            select(ProjectPlan).where(ProjectPlan.project_id.in_(project_ids))
        ).all()
    }
    full_text_used = dict(
        session.exec(
            select(
                Article.project_id, func.count(distinct(ScreeningDecision.article_id))
            )
            .join(Article, Article.id == ScreeningDecision.article_id)
            .where(
                Article.project_id.in_(project_ids),
                ScreeningDecision.source == DecisionSource.ai_agent,
                ScreeningDecision.stage == ScreeningStage.full_text,
            )
            .group_by(Article.project_id)
        ).all()
    )
    enabled = billing_enabled()
    rows = []
    for project in projects:
        plan = project_plans.get(project.id)
        options = _options_for(plan) if enabled else []
        rows.append(
            {
                "id": project.id,
                "name": project.name,
                "plan": plan.tier if plan else "free",
                "plan_label": _plan_label(plan),
                "active": is_active(plan),
                "read_only": enabled and plan is not None and not is_active(plan),
                "expires_at": _aware(plan.expires_at) if plan else None,
                "full_text_used": full_text_used.get(project.id, 0),
                "full_text_limit": plan.fulltext_limit if plan else None,
                "purchase": options[0]["kind"] if options else None,
            }
        )
    return {
        "billing_enabled": enabled,
        "currency": plans.CURRENCY,
        "free_full_text": _usage(
            free_allowance(session, user.id, ScreeningStage.full_text)
        ),
        "free_title_abstract": _usage(
            free_allowance(session, user.id, ScreeningStage.title_abstract)
        ),
        "projects": rows,
    }


def public_plans() -> dict[str, Any]:
    return {
        "billing_enabled": billing_enabled(),
        "currency": plans.CURRENCY,
        "pass_duration_days": plans.PASS_DURATION_DAYS,
        "free": {"fulltext_limit": plans.FREE_FULLTEXT_LIMIT},
        "tiers": [
            {
                "tier": t.code,
                "label": t.label,
                "fulltext_limit": t.fulltext_limit,
                "price_cents": t.price_cents,
            }
            for t in plans.TIERS.values()
        ],
    }


# --- Checkout and webhooks ---------------------------------------------------


async def create_checkout(
    session: Session, project: Project, user: User, tier_code: str
) -> str:
    """Start a Stripe Checkout payment for ``tier_code`` and return its URL.

    Raises:
        ValueError: the tier cannot be bought for this project right now.
        stripe_client.StripeError: Stripe rejected the request.
    """
    settings = get_settings()
    option = next(
        (o for o in upgrade_options(session, project) if o["tier"] == tier_code), None
    )
    if option is None:
        raise ValueError("This pass cannot be bought for this project")
    base = settings.public_app_url.rstrip("/")
    name = (
        option["label"]
        if option["kind"] != "upgrade"
        else (f"Upgrade to {option['label'][0].lower()}{option['label'][1:]}")
    )
    metadata = {
        "project_id": project.id,
        "tier": tier_code,
        "kind": option["kind"],
        "user_id": user.id,
    }
    if option["kind"] == "upgrade":
        plan = get_plan(session, project.id)
        metadata["from_tier"] = plan.tier if plan else None
    params: dict[str, Any] = {
        "mode": "payment",
        "expires_at": int(time.time()) + CHECKOUT_LIFETIME_SECONDS,
        "integration_identifier": CHECKOUT_INTEGRATION_ID,
        "client_reference_id": str(project.id),
        "customer_email": user.email,
        "success_url": f"{base}/projects/{project.id}?billing=success",
        "cancel_url": f"{base}/projects/{project.id}?billing=cancelled",
        "line_items": [
            {
                "quantity": 1,
                "price_data": {
                    "currency": plans.CURRENCY,
                    "unit_amount": option["amount_cents"],
                    "tax_behavior": "inclusive",  # prices include VAT
                    "product_data": {
                        "name": name,
                        "description": f"Excludr project: {project.name}",
                    },
                },
            }
        ],
        "invoice_creation": {"enabled": True},
        # Optional field, so universities get their VAT number on the invoice
        "tax_id_collection": {"enabled": True},
        "metadata": metadata,
        # Copied to the charge, so refund events can be recognised as ours
        "payment_intent_data": {"metadata": metadata},
    }
    if settings.stripe_automatic_tax:
        params["automatic_tax"] = {"enabled": True}
    checkout = await stripe_client.create_checkout_session(
        settings.stripe_secret_key or "", params
    )
    return checkout["url"]


PAID_EVENTS = frozenset(
    {"checkout.session.completed", "checkout.session.async_payment_succeeded"}
)


def handle_event(session: Session, event: dict[str, Any]) -> str:
    """Apply a verified Stripe event once. Returns what happened (for logs/tests).

    Raises:
        EventNotReadyError: the payment it is about is not recorded yet. Nothing
            is stored, so the event is applied when Stripe sends it again.
    """
    event_id = event.get("id")
    if not event_id:
        return "ignored"
    if session.get(StripeEvent, event_id) is not None:
        return "duplicate"
    event_type = str(event.get("type", ""))
    obj = (event.get("data") or {}).get("object") or {}
    if event_type == "charge.refunded" and _is_ours(obj.get("metadata") or {}):
        # Stripe does not promise any order: the payment may still be on its way
        if _find_payment(session, obj.get("payment_intent")) is None:
            raise EventNotReadyError("Refund of a payment that is not recorded yet")
    session.add(StripeEvent(id=event_id, type=event_type[:100]))
    outcome = "ignored"
    if event_type in PAID_EVENTS:
        if obj.get("payment_status") == "paid":
            outcome = _apply_checkout(session, obj)
    elif event_type == "checkout.session.async_payment_failed":
        outcome = _record_failed_payment(session, obj)
    elif event_type == "charge.refunded":
        outcome = _apply_refund(session, obj)
    elif event_type == "charge.dispute.created":
        outcome = _open_dispute(session, obj)
    elif event_type == "charge.dispute.closed":
        outcome = _close_dispute(session, obj)
    session.commit()
    return outcome


def _is_ours(metadata: dict[str, Any]) -> bool:
    """Whether Stripe metadata was set by :func:`create_checkout`.

    The Stripe account may also sell other things.
    """
    return bool(metadata.get("project_id") and metadata.get("tier"))


def _int_or_none(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _lock_project(session: Session, project_id: Optional[int]) -> Optional[Project]:
    """The project, locked so payments for it are applied one at a time."""
    if project_id is None:
        return None
    return session.exec(
        select(Project).where(Project.id == project_id).with_for_update()
    ).first()


def _review_reason(
    plan: Optional[ProjectPlan],
    tier: Optional[plans.Tier],
    metadata: dict[str, Any],
    now: datetime,
) -> Optional[str]:
    """Why a paid checkout no longer fits the project's plan, or None if it does.

    The plan can change between starting a checkout and paying it.
    """
    if tier is None:
        return "unknown_tier"
    active = is_active(plan, now)
    if metadata.get("kind") == "upgrade":
        if not active:
            return "upgrade_without_active_pass"
        if metadata.get("from_tier") not in (None, "", plan.tier):
            return "pass_changed_since_checkout"
        if plan.fulltext_limit >= tier.fulltext_limit:
            return "already_upgraded"
    elif active and plan.tier != tier.code:
        return "other_pass_active"
    return None


def _apply_checkout(session: Session, checkout: dict[str, Any]) -> str:
    """Record a paid checkout and apply its pass.

    The payment is always recorded. If the pass cannot be applied, it is marked
    ``needs_review`` for an admin to refund it or change the pass by hand.
    """
    metadata = checkout.get("metadata") or {}
    if not _is_ours(metadata):
        logger.warning("Paid checkout %s is not a review pass", checkout.get("id"))
        return "ignored"
    project = _lock_project(session, _int_or_none(metadata["project_id"]))
    existing = session.exec(
        select(Payment).where(Payment.stripe_checkout_session_id == checkout.get("id"))
    ).first()
    if existing is not None:
        return "duplicate"  # same checkout reported by another event
    user_id = _int_or_none(metadata.get("user_id"))
    if user_id is not None and session.get(User, user_id) is None:
        user_id = None  # account deleted since
    tier = plans.TIERS.get(metadata["tier"])
    now = _now()
    plan = get_plan(session, project.id) if project else None
    reason = (
        _review_reason(plan, tier, metadata, now) if project else "project_not_found"
    )
    amount = int(checkout.get("amount_total") or 0)
    payment = Payment(
        project_id=project.id if project else None,
        project_name=(project.name if project else f"Project {metadata['project_id']}")[
            :100
        ],
        user_id=user_id,
        stripe_checkout_session_id=str(checkout.get("id")),
        stripe_payment_intent=checkout.get("payment_intent"),
        tier=str(metadata["tier"])[:20],
        kind=str(metadata.get("kind") or "new")[:20],
        amount_cents=amount,
        currency=str(checkout.get("currency") or plans.CURRENCY)[:3],
        status=PaymentStatus.needs_review if reason else PaymentStatus.paid,
        applied=reason is None,
        plan_before=_snapshot(plan),
    )
    session.add(payment)
    details = {
        "tier": payment.tier,
        "amount_cents": amount,
        "checkout": checkout.get("id"),
    }
    if reason or project is None or tier is None:
        logger.error(
            "Paid checkout %s needs review, no pass applied: %s",
            checkout.get("id"),
            reason,
        )
        if project is not None:
            audit.record_event(
                session,
                project.id,
                PAYMENT_NEEDS_REVIEW,
                "payment",
                None,
                user_id,
                {**details, "reason": reason},
            )
        return PAYMENT_NEEDS_REVIEW
    active = is_active(plan, now)
    if plan is None:
        plan = ProjectPlan(
            project_id=project.id,
            tier=tier.code,
            fulltext_limit=tier.fulltext_limit,
            activated_at=now,
            expires_at=now,
            source=PlanSource.stripe,
        )
    if metadata.get("kind") == "upgrade":
        # Paid the difference: bigger limit, same expiry date.
        plan.tier = tier.code
        plan.fulltext_limit = tier.fulltext_limit
        action = PASS_UPGRADED
    elif active:
        # The same pass bought again while running: add another term.
        plan.expires_at = _aware(plan.expires_at) + timedelta(
            days=plans.PASS_DURATION_DAYS
        )
        action = PASS_EXTENDED
    else:
        # New pass, or renewal of an expired one.
        plan.tier = tier.code
        plan.fulltext_limit = tier.fulltext_limit
        plan.activated_at = now
        plan.expires_at = now + timedelta(days=plans.PASS_DURATION_DAYS)
        action = PASS_ACTIVATED
    plan.source = PlanSource.stripe
    plan.stripe_checkout_session_id = checkout.get("id")
    plan.amount_paid_cents = (plan.amount_paid_cents or 0) + amount
    plan.updated_at = now
    session.add(plan)
    audit.record_event(
        session, project.id, action, "project_plan", None, user_id, details
    )
    return action


def _record_failed_payment(session: Session, checkout: dict[str, Any]) -> str:
    """A delayed payment (e.g. a bank debit) failed. No pass was given for it."""
    metadata = checkout.get("metadata") or {}
    project_id = _int_or_none(metadata.get("project_id"))
    if not _is_ours(metadata) or project_id is None:
        return "ignored"
    if session.get(Project, project_id) is None:
        return "ignored"
    audit.record_event(
        session,
        project_id,
        PAYMENT_FAILED,
        "payment",
        None,
        None,
        {"tier": metadata["tier"], "checkout": checkout.get("id")},
    )
    return PAYMENT_FAILED


def _snapshot(plan: Optional[ProjectPlan]) -> Optional[dict[str, Any]]:
    if plan is None:
        return None
    return {
        "tier": plan.tier,
        "fulltext_limit": plan.fulltext_limit,
        "activated_at": _aware(plan.activated_at).isoformat(),
        "expires_at": _aware(plan.expires_at).isoformat(),
        "source": plan.source,
    }


def _find_payment(session: Session, intent: Optional[str]) -> Optional[Payment]:
    """The payment of a Stripe payment intent, with its project locked."""
    if not intent:
        return None
    query = select(Payment).where(Payment.stripe_payment_intent == intent)
    payment = session.exec(query).first()
    if payment is not None and payment.project_id is not None:
        _lock_project(session, payment.project_id)
        session.refresh(payment)
    return payment


def _refund_status(payment: Payment) -> PaymentStatus:
    if payment.refunded_cents >= payment.amount_cents:
        return PaymentStatus.refunded
    if payment.refunded_cents:
        return PaymentStatus.partially_refunded
    return PaymentStatus.paid if payment.applied else PaymentStatus.needs_review


def _record_payment_event(
    session: Session, payment: Payment, action: str, details: dict[str, Any]
) -> str:
    session.add(payment)
    if payment.project_id is not None:
        audit.record_event(
            session,
            payment.project_id,
            action,
            "payment",
            payment.id,
            None,
            {"payment_id": payment.id, **details},
        )
    return action


def _undo_payment(session: Session, payment: Payment) -> bool:
    """Put the plan back as it was before ``payment``, if that is still possible.

    Not for payments that never changed the plan or that later ones built on: an
    admin then adjusts the pass by hand if needed.
    """
    if payment.project_id is None or not payment.applied:
        return False
    latest_id = session.exec(
        select(func.max(Payment.id)).where(
            Payment.project_id == payment.project_id, Payment.applied
        )
    ).one()
    if latest_id != payment.id:
        return False
    _restore_plan(session, payment.project_id, payment.plan_before)
    return True


def _apply_refund(session: Session, charge: dict[str, Any]) -> str:
    """Record a Stripe refund; a full refund of the latest payment undoes it."""
    intent = charge.get("payment_intent")
    payment = _find_payment(session, intent)
    if payment is None:
        logger.warning("Refund for unknown payment intent %s", intent)
        return "ignored"
    payment.refunded_cents = int(charge.get("amount_refunded") or 0)
    payment.status = _refund_status(payment)
    details: dict[str, Any] = {"refunded_cents": payment.refunded_cents}
    # Partial refunds leave the plan alone.
    if payment.status == PaymentStatus.refunded and _undo_payment(session, payment):
        action = PASS_REFUNDED
    else:
        details["plan_unchanged"] = True
        action = PAYMENT_REFUNDED
    return _record_payment_event(session, payment, action, details)


def _open_dispute(session: Session, dispute: dict[str, Any]) -> str:
    """Flag a chargeback. The pass stays until the dispute is lost."""
    payment = _find_payment(session, dispute.get("payment_intent"))
    if payment is None or payment.status == PaymentStatus.dispute_lost:
        return "ignored"  # not ours, or the closing event arrived first
    payment.status = PaymentStatus.disputed
    logger.warning("Payment %s is disputed", payment.id)
    return _record_payment_event(
        session, payment, PAYMENT_DISPUTED, {"reason": dispute.get("reason")}
    )


def _close_dispute(session: Session, dispute: dict[str, Any]) -> str:
    """Settle a dispute: losing the full amount undoes the payment like a refund."""
    payment = _find_payment(session, dispute.get("payment_intent"))
    if payment is None or payment.status == PaymentStatus.dispute_lost:
        return "ignored"
    if dispute.get("status") != "lost":  # won, or an inquiry that was closed
        payment.status = _refund_status(payment)
        return _record_payment_event(
            session, payment, DISPUTE_WON, {"status": dispute.get("status")}
        )
    payment.refunded_cents = min(
        payment.amount_cents,
        payment.refunded_cents + int(dispute.get("amount") or 0),
    )
    payment.status = PaymentStatus.dispute_lost
    full = payment.refunded_cents >= payment.amount_cents
    undone = full and _undo_payment(session, payment)
    details: dict[str, Any] = {"lost_cents": dispute.get("amount")}
    if not undone:
        details["plan_unchanged"] = True
    return _record_payment_event(session, payment, DISPUTE_LOST, details)


def _restore_plan(
    session: Session, project_id: int, before: Optional[dict[str, Any]]
) -> None:
    plan = get_plan(session, project_id)
    if before is None:
        if plan is not None:
            session.delete(plan)  # back to the free tier
        return
    if plan is None:
        plan = ProjectPlan(
            project_id=project_id, amount_paid_cents=0, **_restored(before)
        )
    else:
        for key, value in _restored(before).items():
            setattr(plan, key, value)
    plan.updated_at = _now()
    session.add(plan)


def _restored(before: dict[str, Any]) -> dict[str, Any]:
    return {
        "tier": before["tier"],
        "fulltext_limit": before["fulltext_limit"],
        "activated_at": datetime.fromisoformat(before["activated_at"]),
        "expires_at": datetime.fromisoformat(before["expires_at"]),
        "source": before["source"],
    }


def update_pass(
    session: Session,
    project: Project,
    admin: User,
    fulltext_limit: Optional[int] = None,
    expires_at: Optional[datetime] = None,
) -> ProjectPlan:
    """Change a project's pass by hand: its limit and/or end date.

    Raises:
        LookupError: the project has no pass (grant one instead).
    """
    plan = get_plan(session, project.id)
    if plan is None:
        raise LookupError("This project has no pass; grant one instead")
    before = _snapshot(plan)
    if fulltext_limit is not None:
        plan.fulltext_limit = fulltext_limit
    if expires_at is not None:
        plan.expires_at = _aware(expires_at)
    plan.updated_at = _now()
    session.add(plan)
    audit.record_event(
        session,
        project.id,
        PASS_CHANGED,
        "project_plan",
        None,
        admin.id,
        {"before": before, "after": _snapshot(plan)},
    )
    session.refresh(plan)
    return plan


def grant_pass(
    session: Session,
    project: Project,
    admin: User,
    tier_code: str,
    fulltext_limit: Optional[int],
    days: int,
) -> ProjectPlan:
    """Give a project a pass by hand (invoice/PO payments, pilots, discounts)."""
    tier = plans.TIERS.get(tier_code)
    if tier is None and tier_code != plans.CUSTOM_TIER:
        raise ValueError(f"Unknown tier '{tier_code}'")
    limit = fulltext_limit or (tier.fulltext_limit if tier else None)
    if not limit:
        raise ValueError("A custom pass needs a full-text limit")
    now = _now()
    plan = get_plan(session, project.id) or ProjectPlan(
        project_id=project.id,
        tier=tier_code,
        fulltext_limit=limit,
        activated_at=now,
        expires_at=now,
        source=PlanSource.admin,
    )
    plan.tier = tier_code
    plan.fulltext_limit = limit
    plan.activated_at = now
    plan.expires_at = now + timedelta(days=days)
    plan.source = PlanSource.admin
    plan.granted_by = admin.id
    plan.updated_at = now
    session.add(plan)
    audit.record_event(
        session,
        project.id,
        PASS_GRANTED,
        "project_plan",
        None,
        admin.id,
        {"tier": tier_code, "fulltext_limit": limit, "days": days},
    )
    session.refresh(plan)
    return plan
