"""Furniture status lifecycle.

This is the only module allowed to change a furniture item's ``status``. Every
change goes through ``apply_action`` (or ``apply_edit`` for the one edit that
sends an item back to review), which writes the item, a ``statusHistory`` entry
and a ``notificationsOutbox`` entry in one transaction.

A match lives on the item as ``activeMatch`` and on the case as a ``fulfilment``
slot; both are written here, in the same transaction as the status.

The rules themselves (``decide``, ``plan_edit``, ``allowed_actions``, ``view``,
``ineligible_reason``) are pure functions so they can be tested without
Firestore.
"""

from collections import namedtuple
from datetime import date, datetime, timedelta, timezone

from firebase_admin import firestore

from . import rules
from .headers import item_header
from .scoring import PRIORITY_RANK, case_category, category_key, item_for_case, need_for
from .validation import (
    MIN_PHOTOS, SINGAPORE, clean_text, condition_issue_errors, parse_delivery_date, validate_furniture,
)

COLLECTION = "furniture"
HISTORY = "statusHistory"
OUTBOX = "notificationsOutbox"
CASES = "cases"
PROFILES = "socialWorkerProfiles"

# Mirrored by FURNITURE_STATUSES in frontend/src/common/dto/FurnitureDTO.ts
# (backend/tests/test_type_sync.py keeps the two in step).
STATUSES = (
    # Saved but not submitted (PRD EPIC 2 "Drafts"): never public, never matched.
    "draft",
    "pending_review",
    "available",
    "rejected",
    "matched",
    "to_deliver",
    "in_delivery",
    "delivered",
    "collected",
    "withdrawn",
)

INITIAL_STATUS = "pending_review"

# An item in one of these is held for a case and still on its way there.
ACTIVE_MATCH_STATUSES = ("matched", "to_deliver", "in_delivery")

# What the donor sees: the stages on the status dashboard (PRD EPIC 2).
DONOR_STAGES = (
    "drafts",
    "submitted",
    "matched",
    "to_deliver",
    "in_delivery",
    "delivered",
    "cancelled",
)

DONOR_STAGE = {
    "draft": "drafts",
    "pending_review": "submitted",
    "available": "submitted",
    "matched": "matched",
    "to_deliver": "to_deliver",
    "in_delivery": "in_delivery",
    "delivered": "delivered",
    "collected": "delivered",  # legacy status, read as delivered
    "rejected": "cancelled",
    "withdrawn": "cancelled",
}

Transition = namedtuple("Transition", "to roles needs_reason")

TRANSITIONS = {
    # (from, action): Transition(to, roles, needs_reason)
    ("pending_review", "approve"): Transition("available", {"admin"}, False),
    ("pending_review", "reject"): Transition("rejected", {"admin"}, True),
    ("available", "flag_for_review"): Transition("pending_review", {"admin"}, False),
    # A live listing's reported condition issue, signed off by an admin
    # (rules.condition_review_issues). The status does not change.
    ("available", "review_condition"): Transition("available", {"admin"}, False),
    # Admin override (EPIC 14): take a live listing down, with a reason.
    ("available", "withdraw_listing"): Transition("withdrawn", {"admin"}, True),
    ("pending_review", "cancel_request"): Transition("withdrawn", {"donor"}, True),
    ("available", "cancel_request"): Transition("withdrawn", {"donor"}, True),
    # State 2. A social worker's request holds the item for their case; the
    # donor approves by connecting.
    ("available", "accept_match"): Transition("matched", {"social_worker"}, False),
    ("matched", "connect"): Transition("matched", {"donor"}, False),
    ("matched", "rematch"): Transition("available", {"donor"}, False),
    ("matched", "cancel_donation"): Transition("withdrawn", {"donor"}, True),
    ("matched", "release_match"): Transition("available", {"social_worker", "admin"}, True),
    ("matched", "lapse_match"): Transition("withdrawn", {"system"}, False),
    # State 3. Once connected, the donor proposes a provider, a date and the two
    # addresses; the social worker confirms, or asks for the details again.
    ("matched", "arrange_delivery"): Transition("to_deliver", {"donor"}, False),
    ("to_deliver", "propose_logistics"): Transition("to_deliver", {"donor"}, False),
    ("to_deliver", "confirm_logistics"): Transition("in_delivery", {"social_worker"}, False),
    ("to_deliver", "rearrange_logistics"): Transition("to_deliver", {"social_worker"}, False),
    ("to_deliver", "cancel_donation"): Transition("withdrawn", {"donor"}, True),
    ("to_deliver", "release_match"): Transition("available", {"social_worker", "admin"}, True),
    # States 4 and 5. Either side can say the delivery is done, or call it off.
    ("in_delivery", "complete_delivery"): Transition("delivered", {"donor", "social_worker"}, False),
    ("in_delivery", "cancel_delivery"): Transition(
        "available", {"donor", "social_worker", "admin"}, True
    ),
    # PRD EPIC 2: a draft is submitted once every required answer is in.
    ("draft", "submit"): Transition("pending_review", {"donor"}, False),
    # PRD EPIC 2: a cancelled donation can be listed again with a new deadline.
    ("withdrawn", "relist"): Transition("pending_review", {"donor"}, False),
}

# PRD EPIC 2: an item still not delivered when its deliver-by date has passed is
# cancelled, whatever stage it reached; any match is released and the social
# worker told. The donor can relist it.
EXPIRABLE_STATUSES = ("pending_review", "available", "matched", "to_deliver", "in_delivery")
for _status in EXPIRABLE_STATUSES:
    TRANSITIONS[(_status, "expire")] = Transition("withdrawn", {"system"}, False)

# The waitlist (Figma flow): while an item is held for one case, other social
# workers can queue for it. When it comes back to the pool the first eligible
# entry is matched (settle_waitlist); if it is withdrawn or delivered, the
# waitlist closes. The status does not change.
for _status in ACTIVE_MATCH_STATUSES:
    TRANSITIONS[(_status, "join_waitlist")] = Transition(_status, {"social_worker"}, False)
    TRANSITIONS[(_status, "leave_waitlist")] = Transition(_status, {"social_worker"}, False)

# Swap request ("suggest, don't take"): a more urgent case asks the case holding
# an item to hand it over, while the donor has not yet connected and nothing
# else suits the urgent case. The holder's worker decides. The status does not
# change.
TRANSITIONS[("matched", "request_swap")] = Transition("matched", {"social_worker"}, False)
TRANSITIONS[("matched", "accept_swap")] = Transition("matched", {"social_worker"}, False)
TRANSITIONS[("matched", "decline_swap")] = Transition("matched", {"social_worker"}, False)
TRANSITIONS[("matched", "lapse_swap")] = Transition("matched", {"system"}, False)
SWAP_DAYS = 3

MAX_WAITLIST = 10
# Ended matches kept on an item (the social worker's "Cancelled" view).
ENDED_MATCHES_KEPT = 20
ENDED_VISIBLE_DAYS = 30
ALREADY_REQUESTED = "Already requested by another worker. You can join the waitlist."
WAITLIST_DAYS = 30

# Actions whose actor is not yet a party to the item, and the statuses they apply to.
OPEN_ACTIONS = {
    "accept_match": {"available"},
    "join_waitlist": set(ACTIVE_MATCH_STATUSES),
    "leave_waitlist": set(ACTIVE_MATCH_STATUSES),
    "request_swap": {"matched"},
}

# What a signed-in person can be offered. Mirrored by FURNITURE_ACTIONS in
# frontend/src/common/dto/FurnitureDTO.ts (checked by test_type_sync.py).
CLIENT_ACTIONS = tuple(
    dict.fromkeys(
        action for (_, action), rule in TRANSITIONS.items() if rule.roles - {"system"}
    )
) + ("edit",)

Decision = namedtuple(
    "Decision",
    "to item_updates case_updates notify_uids reason history_extra private_updates other_case_updates",
    defaults=(None, None),
)

CANCELLED_STATUSES = {"rejected", "withdrawn"}
EDITABLE_STATUSES = {"draft", "pending_review", "available"}

# Everything a draft can hold (and so a new listing can be sent with).
DRAFT_FIELDS = {
    "category", "categories", "subcategory", "subcategories", "brand", "modelNumber", "details",
    "description", "condition", "conditionNotes", "dimensionsCm", "dimensionsApproximate", "quantity",
    "photos", "location", "collection", "safety", "expectedDeliveryDate", "usage",
}
# What a donor can still change once submitted (PRD EPIC 2, until matched).
# The category cannot change: start a new donation instead.
EDITABLE_FIELDS = DRAFT_FIELDS - {"category", "categories"}
# Changing any of these on an approved item sends it back for review.
CONTENT_FIELDS = {
    "title", "condition", "conditionNotes", "dimensionsCm", "dimensionsApproximate", "description",
    "photos", "subcategory", "subcategories", "brand", "modelNumber", "usage",
}

REASON_MAX_LEN = 500
# Items are no longer withdrawn near their delivery date, but some were before.
NO_MATCH_REASON = "no_match"
NO_CONNECT_REASON = "no_connect"
DEADLINE_REASON = "deadline_passed"
# Relisting needs a new deliver-by date at least this far away (PRD EPIC 1).
RELIST_MIN_DAYS = 3
CONNECT_DAYS = 5
ADDRESS_MAX_LEN = 200
# "own" is the donor arranging transport themselves. The rest are the providers
# priced in config.LOGISTICS_ESTIMATES (test_lifecycle.py keeps the two in step).
OWN_LOGISTICS = "own"
LOGISTICS_PROVIDERS = ("Ninja Van", "Lalamove", "GoGoVan", OWN_LOGISTICS)
SYSTEM_USER = {"uid": "system", "role": "system"}

# Fields anyone may see on a listing. Addresses never live on the item document.
PUBLIC_FIELDS = (
    "title",
    "category",
    "categories",
    "subcategory",
    "subcategories",
    "usage",
    "brand",
    "modelNumber",
    "details",
    "description",
    "condition",
    "conditionNotes",
    "quantity",
    "photos",
    "location",
    "dimensionsCm",
    "dimensionsApproximate",
    "photoCheck",
    # The admin's sign-off on a reported condition issue: issues, note, time.
    "conditionReview",
    "collection",
    "safety",
    "createdAt",
    "donorId",
)

# Extra fields for the donor who owns the item and for admins.
PARTY_FIELDS = (
    # Questions social workers asked the donor (SC-19): the donor answers them.
    "clarifications",
    "expectedDeliveryDate",
    "thankYouSentAt",
    "cancelReason",
    "deliveryCostAcknowledged",
    "relistedAt",
    "statusChangedAt",
    "updatedAt",
)


class LifecycleError(Exception):
    def __init__(self, status_code, message, current_status=None):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.current_status = current_status


def donor_stage(item):
    return DONOR_STAGE.get(item.get("status"), "submitted")


def active_match(item):
    return (item or {}).get("activeMatch") or {}


def is_connected(item):
    return bool(active_match(item).get("connectedAt"))


def proposal(item):
    """The delivery details the donor has sent, or {} when none are waiting."""
    return active_match(item).get("logistics") or {}


def has_proposal(item):
    return bool(proposal(item))


def waitlist(item):
    """The queue in serving order: case priority (urgent, high, standard),
    then time joined. Entries made before priority was stored count as
    standard. Sorting is stable, so equal priorities keep their joining order."""
    entries = (item or {}).get("waitlist") or []
    # A case that handed the item over in a swap is served first.
    return sorted(entries, key=lambda entry: (
        not entry.get("swappedOut"), PRIORITY_RANK.get(entry.get("priority") or "standard", 2)
    ))


def swap_request(item):
    return (item or {}).get("swapRequest") or {}


def waitlist_position(item, uid):
    """1-based place of this social worker's first entry, or None."""
    for index, entry in enumerate(waitlist(item)):
        if entry.get("socialWorkerId") == uid:
            return index + 1
    return None


def _waitlist_updates(entries):
    """Item fields for a new waitlist. waitlistUids is for array-contains queries,
    waitlistOpen for the background jobs."""
    return {
        "waitlist": entries,
        "waitlistUids": sorted({entry.get("socialWorkerId") for entry in entries if entry.get("socialWorkerId")}),
        "waitlistOpen": bool(entries),
    }


def is_owner(user, item):
    """Whoever submitted the item is its donor, whatever their account role: an
    admin or social worker who lists furniture runs the donor's steps for it."""
    return bool(user and item and user.get("uid") and item.get("donorId") == user.get("uid"))


def acting_roles(user, item):
    """The lifecycle roles this user holds for this item."""
    if not user:
        return set()
    role = user.get("role")
    roles = {role} if role in ("admin", "system") else set()
    if is_owner(user, item):
        roles.add("donor")
    elif role in ("donor", "social_worker"):
        roles.add(role)
    return roles


def is_party(user, item):
    if not user or not item:
        return False
    role, uid = user.get("role"), user.get("uid")
    if role in ("admin", "system") or is_owner(user, item):
        return True
    if not uid:
        return False
    return role == "social_worker" and active_match(item).get("socialWorkerId") == uid


def _may_act(user, item, action):
    """Parties can act. A social worker can also request an available listing,
    which is public anyway; every other status stays hidden from non-parties."""
    if is_party(user, item):
        return True
    return bool(
        user
        and item
        and user.get("role") == "social_worker"
        and item.get("status") in OPEN_ACTIONS.get(action, ())
    )


def _offered(action, item, user):
    """Rules that need only the item, so a button is never shown in vain."""
    if action == "accept_match":
        return user.get("approval") == "approved" and item.get("donorId") != user.get("uid")
    if action == "join_waitlist":
        # Per case, so a worker holding the item for one family can still
        # queue another; _guard_join_waitlist checks the case itself.
        return (
            user.get("approval") == "approved"
            and item.get("donorId") != user.get("uid")
            and len(waitlist(item)) < MAX_WAITLIST
        )
    if action == "leave_waitlist":
        return waitlist_position(item, user.get("uid")) is not None
    if action == "request_swap":
        # Priority and supply depend on the case: matching sets swapAvailable.
        return (
            user.get("approval") == "approved"
            and item.get("donorId") != user.get("uid")
            and not is_connected(item)
            and not swap_request(item)
        )
    if action in ("accept_swap", "decline_swap"):
        return (
            bool(swap_request(item))
            and active_match(item).get("socialWorkerId") == user.get("uid")
            and (action == "decline_swap" or not is_connected(item))
        )
    if action == "connect":
        return not is_connected(item)
    if action == "rematch":
        # The mockup offers "Find another match" only after connecting.
        return is_connected(item)
    if action == "arrange_delivery":
        return is_connected(item)
    if action == "propose_logistics":
        return not has_proposal(item)
    if action in ("confirm_logistics", "rearrange_logistics"):
        return has_proposal(item)
    if action == "review_condition":
        return bool(rules.condition_review_issues(item)) and not rules.condition_signed_off(item)
    if action == "relist":
        return cancel_kind(item) != "removed"
    return True


def allowed_actions(item, user):
    if not user or not item:
        return []
    roles = acting_roles(user, item)
    actions = [
        action
        for (from_status, action), rule in TRANSITIONS.items()
        if from_status == item.get("status")
        and roles & rule.roles
        and _may_act(user, item, action)
        and _offered(action, item, user)
    ]
    if is_owner(user, item) and item.get("status") in EDITABLE_STATUSES:
        actions.append("edit")
    return actions


def ineligible_reason(item, case, today: date, ignore_status=False):
    """Why this item cannot be matched to this case, or None when it can.

    The one definition of eligibility: the suggestion list, the request guard
    and the waitlist all use it. ``ignore_status`` asks whether the case could
    take the item once it is free again (for the waitlist).
    """
    if not ignore_status and item.get("status") != "available":
        return "This item is no longer available"
    if (case.get("status") or "open") != "open":
        return "This case is closed"
    if case.get("id") in (item.get("declinedCaseIds") or []):
        return "This item was already released for this case"
    # A simple same-category match: both forms pick from the same category list.
    need = need_for(item, case)
    if need is None:
        return "This case does not need this kind of furniture"
    if case_category(item, case) in {**(case.get("fulfilment") or {}), **(case.get("delivered") or {})}:
        return "This case already has a match for this need"
    # Item-level checks (size, condition, access...) are not filters here: they
    # give a verdict in rules.evaluate, so the item is still shown with a reason.
    return None


def is_connect_overdue(item, now):
    match = active_match(item)
    connect_by = match.get("connectBy")
    return bool(
        item.get("status") == "matched"
        and connect_by
        and not match.get("connectedAt")
        and now > connect_by
    )


def _check_verdict(item, case, today, payload):
    """Only a shown (eligible) pairing can be requested: a hidden one never, and
    one waiting for an admin only once the admin has cleared it."""
    result = rules.evaluate(item, case, today)
    open_checks = rules.blocking(result["checks"])
    if result["verdict"] == rules.INELIGIBLE:
        reasons = [c["reason"] for c in open_checks if c["verdict"] == rules.INELIGIBLE]
        raise LifecycleError(400, "Not eligible: " + "; ".join(reasons))
    if result["verdict"] == rules.NEEDS_REVIEW:
        raise LifecycleError(409, "Waiting for an admin to review: " + "; ".join(c["reason"] for c in open_checks))


def _acknowledged(item, case, now, payload):
    """History detail: the notes shown on the card that the social worker
    accepted by requesting (and any review checks they confirmed)."""
    checks = rules.evaluate(
        {**item, "status": "available"}, case, now.astimezone(SINGAPORE).date()
    )["checks"]
    out = {}
    notes = [c["rule"] for c in checks if c.get("verdict") == rules.ELIGIBLE]
    if notes:
        out["acceptedNotes"] = notes
    if payload.get("reviewConfirmed") is True:
        out["reviewedRules"] = [c["rule"] for c in rules.blocking(checks)]
    return out


def _guard_accept_match(item, user, payload, ctx, now):
    if user.get("approval") != "approved":
        raise LifecycleError(403, "Your social worker account is awaiting admin approval")
    if item.get("donorId") == user.get("uid"):
        raise LifecycleError(403, "You cannot request your own donation")
    case = ctx.get("case")
    if not case or case.get("socialWorkerId") != user.get("uid"):
        raise LifecycleError(404, "Case not found")
    profile = ctx.get("profile") or {}
    if not profile.get("organisation") or not profile.get("whatsapp"):
        raise LifecycleError(400, "Add your organisation and WhatsApp number first")
    today = now.astimezone(SINGAPORE).date()
    message = ineligible_reason(item, case, today)
    if message:
        raise LifecycleError(400, message)
    _check_verdict(item, case, today, payload)


def _guard_join_waitlist(item, user, payload, ctx, now):
    if user.get("approval") != "approved":
        raise LifecycleError(403, "Your social worker account is awaiting admin approval")
    if is_owner(user, item):
        raise LifecycleError(403, "You cannot request your own donation")
    case = ctx.get("case")
    if not case or case.get("socialWorkerId") != user.get("uid"):
        raise LifecycleError(404, "Case not found")
    profile = ctx.get("profile") or {}
    if not profile.get("organisation") or not profile.get("whatsapp"):
        raise LifecycleError(400, "Add your organisation and WhatsApp number first")
    if active_match(item).get("caseId") == case["id"]:
        raise LifecycleError(409, "This item is already matched to this case")
    if any(entry.get("caseId") == case["id"] for entry in waitlist(item)):
        raise LifecycleError(409, "This case is already on the waitlist", current_status=item.get("status"))
    if len(waitlist(item)) >= MAX_WAITLIST:
        raise LifecycleError(409, "The waitlist for this item is full")
    today = now.astimezone(SINGAPORE).date()
    message = ineligible_reason(item, case, today, ignore_status=True)
    if message:
        raise LifecycleError(400, message)
    _check_verdict({**item, "status": "available"}, case, today, payload)


def _own_entries(item, user, payload):
    """The caller's waitlist entries this leave applies to: the one for
    payload["caseId"] when given, else all of them."""
    case_id = (payload or {}).get("caseId")
    return [
        entry for entry in waitlist(item)
        if entry.get("socialWorkerId") == user.get("uid") and (not case_id or entry.get("caseId") == case_id)
    ]


def _guard_leave_waitlist(item, user, payload, ctx, now):
    if not _own_entries(item, user, payload):
        raise LifecycleError(409, "You are not on the waitlist", current_status=item.get("status"))


def _case_rank(case):
    return PRIORITY_RANK.get((case or {}).get("priority") or "standard", PRIORITY_RANK["standard"])


def swap_blocker(item, case, holder_case, alternatives):
    """Why ``case`` may not ask for ``item`` in a swap, or None when it may.
    ``alternatives``: how many other available items suit the case's need."""
    if is_connected(item):
        return "The donor has already connected with the other household"
    if swap_request(item):
        return "Someone has already asked for this item"
    if not holder_case or holder_case.get("id") == case.get("id"):
        return "This item is already matched to this case"
    if _case_rank(case) >= _case_rank(holder_case):
        return "Only a more urgent case can ask for a swap"
    if alternatives:
        return "Other suitable items are available for this case"
    return None


def _guard_request_swap(item, user, payload, ctx, now):
    if user.get("approval") != "approved":
        raise LifecycleError(403, "Your social worker account is awaiting admin approval")
    if is_owner(user, item):
        raise LifecycleError(403, "You cannot request your own donation")
    case = ctx.get("case")
    if not case or case.get("socialWorkerId") != user.get("uid"):
        raise LifecycleError(404, "Case not found")
    profile = ctx.get("profile") or {}
    if not profile.get("organisation") or not profile.get("whatsapp"):
        raise LifecycleError(400, "Add your organisation and WhatsApp number first")
    blocker = swap_blocker(item, case, ctx.get("holder_case"), ctx.get("alternatives", 0))
    if blocker:
        raise LifecycleError(409, blocker, current_status=item.get("status"))
    today = now.astimezone(SINGAPORE).date()
    message = ineligible_reason(item, case, today, ignore_status=True)
    if message:
        raise LifecycleError(400, message)
    _check_verdict({**item, "status": "available"}, case, today, payload)


def _guard_answer_swap(item, user, payload, ctx, now):
    if not swap_request(item):
        raise LifecycleError(409, "There is no swap request", current_status=item.get("status"))
    if active_match(item).get("socialWorkerId") != user.get("uid"):
        raise LifecycleError(403, "This action is not available")


def _guard_accept_swap(item, user, payload, ctx, now):
    _guard_answer_swap(item, user, payload, ctx, now)
    if is_connected(item):
        raise LifecycleError(409, "The donor has already connected, so the item can no longer be swapped")
    if not ctx.get("swap_case") or ctx["swap_case"].get("status") != "open":
        raise LifecycleError(409, "The other case is no longer open")


def _guard_lapse_swap(item, user, payload, ctx, now):
    requested = swap_request(item).get("requestedAt")
    if not requested or now - requested < timedelta(days=SWAP_DAYS):
        raise LifecycleError(409, "The swap request is still open")


def _guard_connect(item, user, payload, ctx, now):
    if is_connected(item):
        raise LifecycleError(409, "You are already connected", current_status=item.get("status"))


def _guard_rematch(item, user, payload, ctx, now):
    if not is_connected(item):
        raise LifecycleError(403, "This action is not available")


def deadline_passed(item, today):
    """True when the item's deliver-by date is before today."""
    value = item.get("expectedDeliveryDate")
    try:
        deadline = date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return False
    return bool(deadline and deadline < today)


def _guard_expire(item, user, payload, ctx, now):
    if not deadline_passed(item, now.astimezone(SINGAPORE).date()):
        raise LifecycleError(403, "This action is not available")


def _guard_relist(item, user, payload, ctx, now):
    if cancel_kind(item) == "removed":
        raise LifecycleError(403, "This listing was taken down by our team. Please contact us")
    try:
        payload["_relistDate"] = parse_delivery_date(
            payload.get("expectedDeliveryDate"), now.astimezone(SINGAPORE).date(), RELIST_MIN_DAYS
        )
    except ValueError as error:
        raise LifecycleError(400, str(error)) from None


def _guard_submit(item, user, payload, ctx, now):
    """Full checks on a draft, as for a new listing (the address is checked by
    the endpoint, which reads it from the private document)."""
    errors = validate_furniture(item, creating=True)
    missing = [key for key in ("category", "condition", "location", "collection", "expectedDeliveryDate")
               if item.get(key) in (None, "", [], {})]
    if missing:
        errors.insert(0, f"Missing required fields: {', '.join(missing)}")
    if item.get("deliveryCostAcknowledged") is not True:
        errors.append("Please confirm you will cover the delivery cost")
    try:
        parse_delivery_date(item.get("expectedDeliveryDate"), now.astimezone(SINGAPORE).date(), RELIST_MIN_DAYS)
    except ValueError as error:
        errors.append(str(error))
    if errors:
        raise LifecycleError(400, "; ".join(dict.fromkeys(errors)))


def _guard_lapse_match(item, user, payload, ctx, now):
    if not is_connect_overdue(item, now):
        raise LifecycleError(403, "This action is not available")


def _clean_address(value, label):
    try:
        address = clean_text(value, ADDRESS_MAX_LEN)
    except ValueError as error:
        raise LifecycleError(400, f"{label} {error}") from None
    if not address:
        raise LifecycleError(400, f"{label} is required")
    return address


def logistics_request(payload, today: date):
    """The donor's delivery details, checked. Returns (logistics, addresses);
    the addresses are kept apart because they never live on the item."""
    provider = payload.get("provider")
    if provider not in LOGISTICS_PROVIDERS:
        raise LifecycleError(400, "Choose a logistics service")
    addresses = {
        "pickupAddress": _clean_address(payload.get("pickupAddress"), "Pick-up address"),
        "deliveryAddress": _clean_address(payload.get("deliveryAddress"), "Delivery address"),
    }
    try:
        delivery_date = parse_delivery_date(payload.get("deliveryDate"), today)
    except ValueError as error:
        message = str(error).replace("Expected delivery date", "Delivery date")
        raise LifecycleError(400, message) from None
    return {"provider": provider, "deliveryDate": delivery_date}, addresses


def _guard_arrange_delivery(item, user, payload, ctx, now):
    if not is_connected(item):
        raise LifecycleError(403, "This action is not available")


def _guard_propose_logistics(item, user, payload, ctx, now):
    if has_proposal(item):
        raise LifecycleError(
            409, "You have already sent these details", current_status=item.get("status")
        )
    logistics_request(payload, now.astimezone(SINGAPORE).date())


def _guard_needs_proposal(item, user, payload, ctx, now):
    if not has_proposal(item):
        raise LifecycleError(403, "This action is not available")


CONDITION_NOTE_MAX = 500


def _guard_condition_signoff(item, payload):
    """A reported condition issue that needs review (rules.condition_review_issues)
    must be seen by an admin: ticked as reviewed, with a note."""
    if not rules.condition_review_issues(item):
        return
    note = payload.get("conditionNote")
    if payload.get("conditionAccepted") is not True or not isinstance(note, str) or not note.strip():
        raise LifecycleError(
            400,
            "Review the reported condition: tick that you have reviewed it and add a note, or reject the listing",
        )
    if len(note) > CONDITION_NOTE_MAX:
        raise LifecycleError(400, f"Keep the condition note to {CONDITION_NOTE_MAX} characters")


def _condition_signoff(item, payload, now):
    """Item updates recording the admin's sign-off, or {} when nothing needed one."""
    issues = rules.condition_review_issues(item)
    if not issues:
        return {}
    return {"conditionReview": {"issues": issues, "note": payload["conditionNote"].strip(), "at": now.isoformat()}}


def _guard_approve(item, user, payload, ctx, now):
    """SC-27: the admin says whether the photo shows the item type listed, and
    signs off any reported condition issue that needs review."""
    if item.get("photos") and not isinstance(payload.get("photoMatchesCategory"), bool):
        raise LifecycleError(400, "Confirm whether the photo shows the item type listed")
    _guard_condition_signoff(item, payload)


def _effect_approve(item, user, payload, ctx, now):
    # Recorded, never acted on by changing the category (rules.photo flags it).
    matches = payload.get("photoMatchesCategory")
    check = None if not isinstance(matches, bool) else "matches" if matches else "mismatch"
    signoff = _condition_signoff(item, payload, now)
    return {"photoCheck": check, **signoff}, None, [item.get("donorId")], {"photoCheck": check, **signoff}, None


def _guard_review_condition(item, user, payload, ctx, now):
    """A live listing approved before condition sign-off existed (or whose
    answers changed): the admin signs off without taking it down."""
    if not rules.condition_review_issues(item):
        raise LifecycleError(403, "There is no reported condition to review")
    if rules.condition_signed_off(item):
        raise LifecycleError(409, "This condition has already been reviewed")
    _guard_condition_signoff(item, payload)


def _effect_review_condition(item, user, payload, ctx, now):
    signoff = _condition_signoff(item, payload, now)
    return signoff, None, [], signoff, None


GUARDS = {
    "approve": _guard_approve,
    "review_condition": _guard_review_condition,
    "accept_match": _guard_accept_match,
    "join_waitlist": _guard_join_waitlist,
    "leave_waitlist": _guard_leave_waitlist,
    "request_swap": _guard_request_swap,
    "accept_swap": _guard_accept_swap,
    "decline_swap": _guard_answer_swap,
    "lapse_swap": _guard_lapse_swap,
    "connect": _guard_connect,
    "rematch": _guard_rematch,
    "lapse_match": _guard_lapse_match,
    "expire": _guard_expire,
    "relist": _guard_relist,
    "submit": _guard_submit,
    "arrange_delivery": _guard_arrange_delivery,
    "propose_logistics": _guard_propose_logistics,
    "confirm_logistics": _guard_needs_proposal,
    "rearrange_logistics": _guard_needs_proposal,
}

# Actions that keep the status. A repeat tap of one that already went through is
# answered with the current item, as for the actions that change it.
ALREADY_DONE = {
    "connect": is_connected,
    "propose_logistics": has_proposal,
}


def _others(item, user):
    """The donor and the matched social worker, minus whoever acted."""
    uids = [item.get("donorId"), active_match(item).get("socialWorkerId")]
    return [uid for uid in uids if uid and uid != user.get("uid")]


def _fulfilment_for(item, case):
    """Case updates for a new match. An item that covers only some of the parts
    a need asks for (a frame without the mattress) is recorded under
    ``partial`` and the need stays open for the rest; otherwise it fills
    ``fulfilment`` as before."""
    need = need_for(item, case) or {}
    category = case_category(item, case)
    if need.get("components") and rules.remaining_parts(need, case, item["id"]):
        result = rules.covered_parts(item_for_case(item, case), need, case)
        if result and result[1]:
            partial = dict(case.get("partial") or {})
            partial[category] = {**(partial.get(category) or {}), item["id"]: result[0]}
            return {"partial": partial}
    return {"fulfilment": {**(case.get("fulfilment") or {}), category: item["id"]}}


def _without_partial(item, case):
    partial = {}
    for category, held in (case.get("partial") or {}).items():
        kept = {item_id: parts for item_id, parts in (held or {}).items() if item_id != item["id"]}
        if kept:
            partial[category] = kept
    return partial


def _case_slot_freed(item, ctx):
    case = ctx.get("case")
    if not case:
        return None
    fulfilment = {
        key: value
        for key, value in (case.get("fulfilment") or {}).items()
        if value != item["id"]
    }
    updates = {"fulfilment": fulfilment}
    if case.get("partial"):
        updates["partial"] = _without_partial(item, case)
    return updates


def _case_slot_delivered(item, ctx):
    """The need is filled for good: it leaves ``fulfilment`` (so the case is no
    longer locked) and is kept under ``delivered`` (so it is not matched again).
    A partial item stays under ``partial`` instead: the rest is still needed."""
    case = ctx.get("case")
    if not case:
        return None
    category = case_category(item, case)
    if item["id"] in ((case.get("partial") or {}).get(category) or {}):
        return {"fulfilment": _case_slot_freed(item, ctx)["fulfilment"]}
    delivered = {**(case.get("delivered") or {}), category: item["id"]}
    return {**_case_slot_freed(item, ctx), "delivered": delivered}


def _address_cleared(item):
    """The beneficiary's address is only kept while a delivery is being arranged."""
    if item.get("status") in ("to_deliver", "in_delivery"):
        return {"deliveryAddress": None}
    return None


def _match_with(item, **changes):
    return {"activeMatch": {**active_match(item), **changes}}


def _case_id(item):
    return {"caseId": active_match(item).get("caseId")}


# Effects return (item_updates, case_updates, notify_uids, history_extra,
# private_updates). They write whole values, never Firestore sentinels or dotted
# paths, so that {**item, **item_updates} is the item as it will be stored.
# private_updates go to the item's private/contact document: addresses never
# live on the item itself.


def _effect_accept_match(item, user, payload, ctx, now):
    case = ctx["case"]
    match = {
        "caseId": case["id"],
        "socialWorkerId": user["uid"],
        "organisation": ctx["profile"]["organisation"],
        "matchedAt": now,
        "connectBy": now + timedelta(days=CONNECT_DAYS),
        "connectedAt": None,
    }
    # A case matched from the waitlist leaves it.
    remaining = [entry for entry in waitlist(item) if entry.get("caseId") != case["id"]]
    return (
        {"activeMatch": match, **_waitlist_updates(remaining)},
        _fulfilment_for(item, case),
        [item.get("donorId")],
        {"caseId": case["id"], **_acknowledged(item, case, now, payload)},
        None,
    )


def _effect_join_waitlist(item, user, payload, ctx, now):
    case = ctx["case"]
    entry = {
        "caseId": case["id"],
        "socialWorkerId": user["uid"],
        "organisation": ctx["profile"]["organisation"],
        "requestedAt": now,
        # Orders the queue (waitlist()); kept as it was when the case joined.
        "priority": case.get("priority") if case.get("priority") in PRIORITY_RANK else "standard",
    }
    history = {"caseId": case["id"], **_acknowledged(item, case, now, payload)}
    return _waitlist_updates([*waitlist(item), entry]), None, [], history, None


def _effect_leave_waitlist(item, user, payload, ctx, now):
    leaving = _own_entries(item, user, payload)
    remaining = [entry for entry in waitlist(item) if entry not in leaving]
    return _waitlist_updates(remaining), None, [], {"caseIds": [e.get("caseId") for e in leaving]}, None


def _effect_request_swap(item, user, payload, ctx, now):
    case = ctx["case"]
    request_entry = {
        "caseId": case["id"],
        "socialWorkerId": user["uid"],
        "organisation": ctx["profile"]["organisation"],
        "priority": case.get("priority") if case.get("priority") in PRIORITY_RANK else "standard",
        "requestedAt": now,
    }
    holder = active_match(item).get("socialWorkerId")
    return {"swapRequest": request_entry}, None, [holder] if holder else [], {"caseId": case["id"]}, None


def _effect_accept_swap(item, user, payload, ctx, now):
    """The item moves to the more urgent case. The case that gave it up goes
    first on the waitlist, so it gets the item back if the swap falls through."""
    request_entry = swap_request(item)
    old = active_match(item)
    new_case = ctx["swap_case"]
    match = {
        "caseId": new_case["id"],
        "socialWorkerId": request_entry.get("socialWorkerId"),
        "organisation": request_entry.get("organisation"),
        "matchedAt": now,
        "connectBy": now + timedelta(days=CONNECT_DAYS),
        "connectedAt": None,
    }
    holder_entry = {
        "caseId": old.get("caseId"),
        "socialWorkerId": old.get("socialWorkerId"),
        "organisation": old.get("organisation"),
        "requestedAt": now,
        "priority": (ctx.get("case") or {}).get("priority") or "standard",
        "swappedOut": True,
    }
    queue = [e for e in waitlist(item) if e.get("caseId") not in (new_case["id"], old.get("caseId"))]
    return (
        {"activeMatch": match, "swapRequest": None, **_waitlist_updates([holder_entry, *queue])},
        _case_slot_freed(item, ctx),
        [uid for uid in (request_entry.get("socialWorkerId"), item.get("donorId")) if uid],
        {"caseId": new_case["id"], "fromCaseId": old.get("caseId")},
        None,
        {new_case["id"]: _fulfilment_for(item, new_case)},
    )


def _effect_swap_closed(item, user, payload, ctx, now):
    requester = swap_request(item).get("socialWorkerId")
    return (
        {"swapRequest": None},
        None,
        [requester] if requester else [],
        {"caseId": swap_request(item).get("caseId")},
        None,
    )


def _effect_connect(item, user, payload, ctx, now):
    # The donor (who acted) also gets the Figma's next-steps confirmation.
    notify = [*_others(item, user), *([item["donorId"]] if item.get("donorId") else [])]
    return _match_with(item, connectedAt=now), None, list(dict.fromkeys(notify)), _case_id(item), None


def _actor_kind(user, item):
    if is_owner(user, item):
        return "donor"
    return user.get("role") if user.get("role") in ("admin", "system") else "social_worker"


def _ended_updates(item, user, payload, action, now):
    """Item fields that keep a record of a match that ended, so the social
    worker still sees it (as cancelled) after it left their matches."""
    match = active_match(item)
    reason = payload.get("reason")
    entry = {
        "socialWorkerId": match.get("socialWorkerId"),
        "caseId": match.get("caseId"),
        "kind": action,
        "by": _actor_kind(user, item),
        "reason": reason[:REASON_MAX_LEN] if isinstance(reason, str) else None,
        "at": now,
    }
    ended = [*(item.get("endedMatches") or []), entry][-ENDED_MATCHES_KEPT:]
    return {
        "endedMatches": ended,
        "endedMatchUids": sorted({e.get("socialWorkerId") for e in ended if e.get("socialWorkerId")}),
    }


def _match_ended(action, declines):
    """The effect of every way a match ends. ``declines``: the case may not be
    matched to the item again (it was released or sent back by the donor)."""
    def effect(item, user, payload, ctx, now):
        case_id = active_match(item).get("caseId")
        updates = {"activeMatch": None, "swapRequest": None, **_ended_updates(item, user, payload, action, now)}
        if declines:
            updates["declinedCaseIds"] = [*(item.get("declinedCaseIds") or []), case_id]
        return (
            updates,
            _case_slot_freed(item, ctx),
            _others(item, user),
            {"caseId": case_id},
            _address_cleared(item),
        )
    return effect


def _effect_arrange_delivery(item, user, payload, ctx, now):
    return {}, None, _others(item, user), _case_id(item), None


def _effect_propose_logistics(item, user, payload, ctx, now):
    logistics, addresses = logistics_request(payload, now.astimezone(SINGAPORE).date())
    return (
        _match_with(item, logistics={**logistics, "proposedAt": now}),
        None,
        _others(item, user),
        _case_id(item),
        addresses,
    )


def _effect_confirm_logistics(item, user, payload, ctx, now):
    return (
        _match_with(item, logistics={**proposal(item), "confirmedAt": now}),
        None,
        _others(item, user),
        _case_id(item),
        None,
    )


def _effect_rearrange_logistics(item, user, payload, ctx, now):
    return _match_with(item, logistics=None), None, _others(item, user), _case_id(item), None


def _effect_complete_delivery(item, user, payload, ctx, now):
    # activeMatch stays, so the social worker still sees the item they received.
    return (
        _match_with(item, deliveredAt=now),
        _case_slot_delivered(item, ctx),
        _others(item, user),
        _case_id(item),
        _address_cleared(item),
    )


def _effect_expire(item, user, payload, ctx, now):
    if active_match(item):
        return _match_ended("expire", declines=False)(item, user, payload, ctx, now)
    return {}, None, [item.get("donorId")], {}, None


def _effect_relist(item, user, payload, ctx, now):
    return (
        {
            "expectedDeliveryDate": payload["_relistDate"],
            "cancelReason": None,
            "cancelledBy": None,
            "activeMatch": None,
            "swapRequest": None,
            "submittedAt": now,
            "relistedAt": now,
        },
        None,
        [],
        {},
        None,
    )


def _effect_submit(item, user, payload, ctx, now):
    return {"submittedAt": now}, None, [item.get("donorId")], {}, None


EFFECTS = {
    "approve": _effect_approve,
    "expire": _effect_expire,
    "relist": _effect_relist,
    "submit": _effect_submit,
    "review_condition": _effect_review_condition,
    "accept_match": _effect_accept_match,
    "join_waitlist": _effect_join_waitlist,
    "leave_waitlist": _effect_leave_waitlist,
    "request_swap": _effect_request_swap,
    "accept_swap": _effect_accept_swap,
    "decline_swap": _effect_swap_closed,
    "lapse_swap": _effect_swap_closed,
    "connect": _effect_connect,
    "rematch": _match_ended("rematch", declines=True),
    "release_match": _match_ended("release_match", declines=True),
    "cancel_donation": _match_ended("cancel_donation", declines=False),
    "lapse_match": _match_ended("lapse_match", declines=False),
    "arrange_delivery": _effect_arrange_delivery,
    "propose_logistics": _effect_propose_logistics,
    "confirm_logistics": _effect_confirm_logistics,
    "rearrange_logistics": _effect_rearrange_logistics,
    "complete_delivery": _effect_complete_delivery,
    "cancel_delivery": _match_ended("cancel_delivery", declines=True),
}


def decide(item, action, user, payload, now, ctx=None):
    """Check an action against the rules. Returns a Decision.

    ``ctx`` holds the other documents a match action needs: ``case`` and, for a
    request, the social worker's ``profile``.
    """
    if (
        action == "accept_match"
        and item
        and user.get("role") == "social_worker"
        and item.get("status") in ACTIVE_MATCH_STATUSES
        and not is_party(user, item)
    ):
        # SC-11: the transaction let another request through first. Say so,
        # with the status, rather than "not found" (the item is still offered
        # to this worker as a waitlist suggestion).
        raise LifecycleError(409, ALREADY_REQUESTED, current_status=item.get("status"))

    if not _may_act(user, item, action):
        raise LifecycleError(404, "Furniture not found")

    current = item.get("status")
    expected = payload.get("expected_status")
    if not expected:
        raise LifecycleError(400, "expected_status is required")
    if expected != current:
        raise LifecycleError(
            409,
            "This item was updated elsewhere",
            current_status=current,
        )

    rule = TRANSITIONS.get((current, action))
    if rule is None or not acting_roles(user, item) & rule.roles:
        raise LifecycleError(403, "This action is not available")

    try:
        reason = clean_text(payload.get("reason"), REASON_MAX_LEN)
    except ValueError as error:
        raise LifecycleError(400, f"Reason {error}") from None
    if rule.needs_reason and not reason:
        raise LifecycleError(400, "Please tell us why")

    ctx = ctx or {}
    guard = GUARDS.get(action)
    if guard:
        guard(item, user, payload, ctx, now)

    updates = {"updatedAt": now}
    if rule.to != current:
        updates.update(status=rule.to, statusChangedAt=now)
    if rule.to in CANCELLED_STATUSES:
        updates["cancelReason"] = reason
        updates["cancelledBy"] = user["uid"]

    case_updates, notify_uids, history_extra = None, [item.get("donorId")], {}
    private_updates = other_case_updates = None
    effect = EFFECTS.get(action)
    if effect:
        result = effect(item, user, payload, ctx, now)
        item_updates, case_updates, notify_uids, history_extra, private_updates = result[:5]
        if len(result) > 5:
            other_case_updates = result[5]
        updates.update(item_updates)
    return Decision(
        rule.to, updates, case_updates, notify_uids, reason, history_extra, private_updates,
        other_case_updates,
    )


def clarification_request(item, questions, rule_name, user, now):
    """SC-19: an admin asks the donor a question an admin check raised
    (``questions``: rules.admin_questions). A condition sign-off is the admin's
    own call, never a question for the donor. Returns the clarification entry
    to add to ``item.clarifications``."""
    if item.get("status") not in ("available", "pending_review"):
        raise LifecycleError(409, "This item is no longer available", current_status=item.get("status"))
    if user.get("role") != "admin":
        raise LifecycleError(403, "Only an admin asks the donor")
    if not any(q["rule"] == rule_name and not q.get("signoff") for q in questions):
        raise LifecycleError(400, "There is no open question for the donor on this")
    if any(
        entry.get("rule") == rule_name and not entry.get("answeredAt")
        for entry in item.get("clarifications") or []
    ):
        raise LifecycleError(409, "The donor has already been asked this")
    return {
        "rule": rule_name,
        **rules.clarification(item, rule_name),
        "askedBy": user.get("uid"),
        "askedAt": now.isoformat(),
        "answeredAt": None,
    }


def _answered(item, changes, now):
    """Clarifications the donor's edit answers (its detail field now has a
    definite answer). Returns the new list, or None when nothing changed."""
    entries = item.get("clarifications") or []
    details = changes.get("details")
    if not entries or not isinstance(details, dict):
        return None
    updated, changed = [], False
    for entry in entries:
        field = entry.get("field")
        answer = details.get(field) if field else None
        if (
            not entry.get("answeredAt")
            and field
            and answer not in (None, "", "Not sure")
            and answer != (item.get("details") or {}).get(field)
        ):
            entry = {**entry, "answeredAt": now.isoformat()}
            changed = True
        updated.append(entry)
    return updated if changed else None


def plan_edit(item, user, changes, now):
    """Check a donor's edit. Returns (item_updates, history_entry_or_None)."""
    if not item or not is_owner(user, item):
        raise LifecycleError(404, "Furniture not found")

    current = item.get("status")
    if current not in EDITABLE_STATUSES:
        raise LifecycleError(
            409,
            "This donation can no longer be edited",
            current_status=current,
        )
    draft = current == "draft"
    # "title" from older clients is kept as sent; otherwise it is rebuilt.
    allowed = (DRAFT_FIELDS | {"deliveryCostAcknowledged"} if draft else EDITABLE_FIELDS) | {"title"}
    not_allowed = sorted(set(changes) - allowed)
    if not_allowed:
        raise LifecycleError(400, f"These cannot be changed now: {', '.join(not_allowed)}")
    errors = validate_furniture(changes)
    if "details" in changes and not draft:
        errors += condition_issue_errors(item.get("category"), changes.get("details"))
    photos = changes.get("photos")
    if not draft and isinstance(photos, list) and len(photos) < MIN_PHOTOS:
        errors.append(f"Keep at least {MIN_PHOTOS} photos")
    if errors:
        raise LifecycleError(400, "; ".join(dict.fromkeys(errors)))

    updates = {**changes, "updatedAt": now}
    if "title" not in changes:
        updates["title"] = item_header({**item, **changes})
    if draft:
        return updates, None
    # A detail answer clears the donor's open questions about it. Details are
    # not content: answering does not send the listing back for review.
    answered = _answered(item, changes, now)
    if answered is not None:
        updates["clarifications"] = answered
    content_changed = any(
        key in CONTENT_FIELDS and item.get(key) != value
        for key, value in changes.items()
    )
    # A newly reported condition issue that needs review goes back to an admin.
    new_issues = set(rules.condition_review_issues({**item, **changes})) - set(
        rules.condition_review_issues(item)
    ) - set((item.get("conditionReview") or {}).get("issues") or [])
    if current == "available" and (content_changed or new_issues):
        updates.update(status="pending_review", statusChangedAt=now)
        return updates, history_entry(
            "available", "pending_review", "edit_resubmit", user, now
        )
    return updates, None


def history_entry(from_status, to_status, action, user, now, reason=None, **extra):
    return {
        "from": from_status,
        "to": to_status,
        "action": action,
        "actorUid": user["uid"],
        "role": user.get("role"),
        "at": now,
        "reason": reason,
        **extra,
    }


def outbox_entry(kind, furniture_id, to_uid, now, **extra):
    return {
        "type": kind,
        "furnitureId": furniture_id,
        "toUid": to_uid,
        "createdAt": now,
        "sentAt": None,
        **extra,
    }


def _iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


def cancel_kind(item):
    """Why a cancelled item was cancelled, so the client need not read the free-text reason."""
    if item.get("status") == "rejected":
        return "rejected"
    cancelled_by = item.get("cancelledBy")
    if cancelled_by != SYSTEM_USER["uid"]:
        # An admin taking a listing down (withdraw_listing) is not the donor's doing.
        if cancelled_by and item.get("donorId") and cancelled_by != item.get("donorId"):
            return "removed"
        return "donor"
    if item.get("cancelReason") in (NO_CONNECT_REASON, DEADLINE_REASON):
        return item.get("cancelReason")
    return NO_MATCH_REASON


def match_summary(item, user, contact, now):
    """The active match as a party sees it. The social worker's WhatsApp number
    goes to the donor; the case goes to the social worker."""
    match = active_match(item)
    role = user.get("role")
    summary = {
        "organisation": match.get("organisation"),
        "matchedAt": _iso(match.get("matchedAt")),
        "connectBy": _iso(match.get("connectBy")),
        "connectedAt": _iso(match.get("connectedAt")),
        "connected": is_connected(item),
        "overdue": is_connect_overdue(item, now),
    }
    if has_proposal(item):
        summary["logistics"] = {key: _iso(value) for key, value in proposal(item).items()}
    if (role == "admin" or is_owner(user, item)) and (contact or {}).get("whatsapp"):
        summary["whatsapp"] = contact["whatsapp"]
    if role in ("social_worker", "admin"):
        summary["caseId"] = match.get("caseId")
    return summary


def view(item, user, private=None, contact=None, now=None):
    """What the client gets: public fields, plus owner-only fields for a party.

    ``contact`` is the matched social worker's profile, when the caller loaded it.
    """
    out = {key: _iso(item[key]) for key in PUBLIC_FIELDS if key in item}
    # Reported condition issues no admin has signed off yet (admin dashboard).
    signed = set((item.get("conditionReview") or {}).get("issues") or [])
    out["conditionToReview"] = [i for i in rules.condition_review_issues(item) if i not in signed]
    out.update({
        "id": item["id"],
        "status": item.get("status"),
        "donorStage": donor_stage(item),
        "allowedActions": allowed_actions(item, user),
        "submittedAt": _iso(item.get("submittedAt") or item.get("createdAt")),
        "waitlistLength": len(waitlist(item)),
    })
    position = waitlist_position(item, (user or {}).get("uid"))
    if position:
        out["waitlistPosition"] = position
    if is_party(user, item):
        out.update({key: _iso(item[key]) for key in PARTY_FIELDS if key in item})
        if item.get("status") in CANCELLED_STATUSES:
            out["cancelKind"] = cancel_kind(item)
        if active_match(item):
            out["matchSummary"] = match_summary(item, user, contact, now or _utcnow())
        if waitlist(item):
            # Who is waiting, without the cases: the donor sees "2 people waiting".
            out["waitlist"] = [
                {"organisation": entry.get("organisation"), "requestedAt": _iso(entry.get("requestedAt"))}
                for entry in waitlist(item)
            ]
        if private is not None:
            out["private"] = private
    request_entry = swap_request(item)
    if request_entry:
        uid = (user or {}).get("uid")
        if active_match(item).get("socialWorkerId") == uid or (user or {}).get("role") == "admin":
            out["swapRequest"] = {
                "organisation": request_entry.get("organisation"),
                "priority": request_entry.get("priority"),
                "requestedAt": _iso(request_entry.get("requestedAt")),
            }
        if request_entry.get("socialWorkerId") == uid:
            out["swapRequestedByMe"] = True
    return out


def ended_matches_for(item, uid, now):
    """The caller's matches on this item that ended in the last
    ENDED_VISIBLE_DAYS, newest first."""
    cutoff = now - timedelta(days=ENDED_VISIBLE_DAYS)
    return [
        {**entry, "at": _iso(entry.get("at"))}
        for entry in reversed(item.get("endedMatches") or [])
        if entry.get("socialWorkerId") == uid and entry.get("at") and entry["at"] >= cutoff
    ]


def lapse_swaps(db, now):
    """Close swap requests the holder has not answered in SWAP_DAYS."""
    lapsed = []
    query = db.collection(COLLECTION).where("status", "==", "matched")
    for snapshot in query.stream():
        item = _snapshot_item(snapshot)
        requested = swap_request(item).get("requestedAt")
        if not requested or now - requested < timedelta(days=SWAP_DAYS):
            continue
        try:
            _, changed = apply_action(db, snapshot.reference, "lapse_swap", SYSTEM_USER,
                                      {"expected_status": "matched"})
        except LifecycleError:
            continue
        if changed:
            lapsed.append(snapshot.id)
    return lapsed


def _utcnow():
    return datetime.now(timezone.utc)


def _snapshot_item(snapshot):
    return {**snapshot.to_dict(), "id": snapshot.id} if snapshot.exists else None


def apply_action(db, reference, action, user, payload):
    """Run an action in a transaction. Returns (item, changed).

    ``changed`` is False when a repeat tap of an action that already went
    through is answered with the current item instead of a 409.
    """
    return _apply_action(db.transaction(), db, reference, action, user, payload)


@firestore.transactional
def _apply_action(transaction, db, reference, action, user, payload):
    item = _snapshot_item(reference.get(transaction=transaction))

    if (
        is_party(user, item)
        and payload.get("expected_status")
        and payload.get("expected_status") != item.get("status")
    ):
        latest = list(transaction.get(
            reference.collection(HISTORY)
            .order_by("at", direction=firestore.Query.DESCENDING)
            .limit(1)
        ))
        last = latest[0].to_dict() if latest else None
        if (
            last
            and last.get("action") == action
            and last.get("actorUid") == user["uid"]
            and last.get("to") == item.get("status")
            # A request for a different case is not a repeat of the first one.
            and (action != "accept_match" or last.get("caseId") == payload.get("caseId"))
        ):
            return item, False

    # These keep the status, so the check above never sees their repeat tap.
    already_done = ALREADY_DONE.get(action)
    if (
        already_done
        and is_party(user, item)
        and payload.get("expected_status") == item.get("status")
        and (item.get("status"), action) in TRANSITIONS
        and acting_roles(user, item) & TRANSITIONS[(item.get("status"), action)].roles
        and already_done(item)
    ):
        return item, False

    ctx, case_reference = _load_context(transaction, db, item, action, user, payload)

    now = _utcnow()
    decision = decide(item, action, user, payload, now, ctx)

    transaction.update(reference, decision.item_updates)
    if decision.case_updates and case_reference:
        transaction.update(case_reference, decision.case_updates)
    for other_case_id, other_updates in (decision.other_case_updates or {}).items():
        if other_updates:
            transaction.update(db.collection(CASES).document(other_case_id), other_updates)
    if decision.private_updates:
        transaction.set(
            reference.collection("private").document("contact"),
            decision.private_updates,
            merge=True,
        )
    transaction.set(
        reference.collection(HISTORY).document(),
        history_entry(
            item["status"], decision.to, action, user, now, decision.reason,
            **decision.history_extra,
        ),
    )
    for uid in decision.notify_uids:
        transaction.set(
            db.collection(OUTBOX).document(),
            outbox_entry(action, item["id"], uid, now),
        )
    return {**item, **decision.item_updates}, True


def _load_context(transaction, db, item, action, user, payload):
    """Read the case (and, for a request, the social worker's profile) a match
    action needs. Returns (ctx, case_reference). Reads only; writes come after."""
    if not item or action not in EFFECTS:
        return {}, None

    if action in ("accept_match", "join_waitlist", "request_swap"):
        case_id = payload.get("caseId")
    elif action == "leave_waitlist":
        return {}, None
    else:
        case_id = active_match(item).get("caseId")
    if not isinstance(case_id, str) or not case_id:
        return {}, None

    def read_case(some_id):
        if not isinstance(some_id, str) or not some_id:
            return None
        snapshot = db.collection(CASES).document(some_id).get(transaction=transaction)
        return {**snapshot.to_dict(), "id": snapshot.id} if snapshot.exists else None

    ctx = {}
    case_reference = db.collection(CASES).document(case_id)
    ctx_case = read_case(case_id)
    if ctx_case:
        ctx["case"] = ctx_case
    else:
        case_reference = None

    if action in ("accept_match", "join_waitlist", "request_swap") and user.get("uid"):
        profile = db.collection(PROFILES).document(user["uid"]).get(transaction=transaction)
        ctx["profile"] = profile.to_dict() or {}
    if action == "request_swap":
        ctx["holder_case"] = read_case(active_match(item).get("caseId"))
        if ctx_case:
            ctx["alternatives"] = suitable_alternatives(db, item, ctx_case)
    if action == "accept_swap":
        ctx["swap_case"] = read_case(swap_request(item).get("caseId"))
    return ctx, case_reference


def suitable_alternatives(db, item, case, today=None):
    """How many available items, other than ``item``, of the same category the
    case could request right now (shown, not waiting for an admin)."""
    today = today or _utcnow().astimezone(SINGAPORE).date()
    count = 0
    for snapshot in db.collection(COLLECTION).where("status", "==", "available").stream():
        other = _snapshot_item(snapshot)
        if other["id"] == item.get("id") or category_key(other) != category_key(item):
            continue
        if ineligible_reason(other, case, today):
            continue
        if rules.evaluate(other, case, today)["verdict"] == rules.ELIGIBLE:
            count += 1
    return count


def apply_edit(db, reference, user, changes, private_changes):
    return _apply_edit(db.transaction(), reference, user, changes, private_changes)


@firestore.transactional
def _apply_edit(transaction, reference, user, changes, private_changes):
    item = _snapshot_item(reference.get(transaction=transaction))
    now = _utcnow()
    updates, history = plan_edit(item, user, changes, now)

    transaction.update(reference, updates)
    if private_changes:
        transaction.set(
            reference.collection("private").document("contact"),
            private_changes,
            merge=True,
        )
    if history:
        transaction.set(reference.collection(HISTORY).document(), history)
    return {**item, **updates}


def _remove_from_waitlist(db, reference, case_id):
    @firestore.transactional
    def remove(transaction):
        item = _snapshot_item(reference.get(transaction=transaction))
        if not item:
            return
        remaining = [entry for entry in waitlist(item) if entry.get("caseId") != case_id]
        transaction.update(reference, _waitlist_updates(remaining))

    remove(db.transaction())


def _queue_outbox(db, kind, item, entry, now):
    db.collection(OUTBOX).document().set(
        outbox_entry(
            kind, item["id"], entry.get("socialWorkerId"), now,
            toRole="social_worker", organisation=entry.get("organisation"),
        )
    )


def settle_waitlist(db, reference, item, now=None):
    """After an action: when the item is back in the pool, match the first
    eligible case on its waitlist; when it can no longer be matched (withdrawn,
    rejected, delivered), close the waitlist. Returns what happened.

    Runs after the action's own transaction. Each promotion is an ordinary
    accept_match (all its checks, in its own transaction), so a race with a
    social worker requesting the item directly is safe: whoever commits first
    wins and the other gets a 409.
    """
    now = now or _utcnow()
    if not item or not waitlist(item):
        return {}
    status = item.get("status")
    if status in ACTIVE_MATCH_STATUSES:
        return {}

    if status != "available":
        for entry in waitlist(item):
            _queue_outbox(db, "waitlist_closed", item, entry, now)
        reference.update(_waitlist_updates([]))
        return {"closed": len(waitlist(item))}

    dropped = 0
    for entry in waitlist(item):
        user = {"uid": entry.get("socialWorkerId"), "role": "social_worker", "approval": "approved"}
        try:
            matched, changed = apply_action(
                db, reference, "accept_match", user,
                {"expected_status": "available", "caseId": entry.get("caseId")},
            )
        except LifecycleError as error:
            if error.status_code == 409:
                return {"dropped": dropped}  # someone else took it first
            _remove_from_waitlist(db, reference, entry.get("caseId"))
            _queue_outbox(db, "waitlist_closed", item, entry, now)
            dropped += 1
            continue
        if changed:
            _queue_outbox(db, "waitlist_promoted", matched, entry, now)
            return {"promoted": entry.get("caseId"), "dropped": dropped}
    return {"dropped": dropped}


def expire_waitlists(db, now):
    """Drop waitlist entries older than WAITLIST_DAYS (Figma: a request with no
    successful match after 30 days is dropped) and settle any waitlist left on
    an item that is no longer held. Returns counts."""
    expired = settled = 0
    cutoff = now - timedelta(days=WAITLIST_DAYS)
    for snapshot in db.collection(COLLECTION).where("waitlistOpen", "==", True).stream():
        item = _snapshot_item(snapshot)
        stale = [entry for entry in waitlist(item) if (entry.get("requestedAt") or now) < cutoff]
        for entry in stale:
            _remove_from_waitlist(db, snapshot.reference, entry.get("caseId"))
            _queue_outbox(db, "waitlist_expired", item, entry, now)
            expired += 1
        if item.get("status") not in ACTIVE_MATCH_STATUSES:
            fresh = _snapshot_item(snapshot.reference.get())
            if settle_waitlist(db, snapshot.reference, fresh, now):
                settled += 1
    return {"expired": expired, "settled": settled}


def lapse_overdue(db, now):
    """Withdraw matched items whose donor did not connect in time. Returns their ids."""
    lapsed = []
    query = db.collection(COLLECTION).where("status", "==", "matched")
    for snapshot in query.stream():
        if not is_connect_overdue(_snapshot_item(snapshot), now):
            continue
        try:
            _, changed = apply_action(
                db,
                snapshot.reference,
                "lapse_match",
                SYSTEM_USER,
                {"expected_status": "matched", "reason": NO_CONNECT_REASON},
            )
        except LifecycleError:
            continue  # the donor connected since the query ran
        if changed:
            lapsed.append(snapshot.id)
            settle_waitlist(db, snapshot.reference, _snapshot_item(snapshot.reference.get()), now)
    return lapsed


def expire_past_deadline(db, now):
    """Cancel items whose deliver-by date has passed (PRD EPIC 2). Returns their ids."""
    today = now.astimezone(SINGAPORE).date()
    expired = []
    for status in EXPIRABLE_STATUSES:
        for snapshot in db.collection(COLLECTION).where("status", "==", status).stream():
            item = _snapshot_item(snapshot)
            if not deadline_passed(item, today):
                continue
            try:
                _, changed = apply_action(
                    db, snapshot.reference, "expire", SYSTEM_USER,
                    {"expected_status": status, "reason": DEADLINE_REASON},
                )
            except LifecycleError:
                continue  # changed since the query ran
            if changed:
                expired.append(snapshot.id)
    return expired
