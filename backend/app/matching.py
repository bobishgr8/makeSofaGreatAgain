"""Matching: which furniture a social worker sees for a case, in which group
and order, and the request for clarification from the donor. The tunable
numbers come from matching_settings (kept out of the repository).
"""

from datetime import datetime, timezone

from firebase_admin import firestore
from flask import Blueprint, g, jsonify, request

from . import lifecycle, rules
from .auth import require_auth
from .firebase import get_db
from .matching_settings import SETTINGS as _S
from .furniture import _item, _private_ref
from .scoring import PRIORITY_RANK, category_key, need_for, score_match
from .validation import today_sgt

matching_bp = Blueprint("matching", __name__, url_prefix="/api/matches")

SUGGESTION_LIMIT = 10
CONTESTED_PENALTY = _S["contested_penalty"]
# Items already held for another case that this case could queue for.
WAITLIST_SUGGESTION_LIMIT = 5


@matching_bp.get("")
@require_auth({"social_worker", "admin"}, require_approval=True)
def list_matches():
    """The furniture matched to the caller's cases, from the request through to
    delivery (every match for an admin)."""
    db = get_db()
    query = db.collection(lifecycle.COLLECTION)
    if g.user["role"] == "admin":
        query = query.where("status", "in", [*lifecycle.ACTIVE_MATCH_STATUSES, "delivered"])
    else:
        query = query.where("activeMatch.socialWorkerId", "==", g.user["uid"])
    snapshots = list(query.limit(100).stream())

    privates = {}
    if snapshots:
        for private in db.get_all([_private_ref(s.reference) for s in snapshots]):
            privates[private.reference.parent.parent.id] = private.to_dict() or {}

    return jsonify([
        lifecycle.view(_item(snapshot), g.user, privates.get(snapshot.id, {}))
        for snapshot in snapshots
    ])


@matching_bp.get("/suggestions")
@require_auth({"social_worker", "admin"})
def suggest_matches():
    """Rank the available furniture for one case. Nothing is stored: a match
    only exists once the social worker requests an item (lifecycle accept_match),
    which still needs an approved account that owns the case."""
    db = get_db()
    case_id = request.args.get("caseId")
    if not case_id:
        return jsonify({"error": "caseId is required"}), 400
    case_document = db.collection(lifecycle.CASES).document(case_id).get()
    if not case_document.exists:
        return jsonify({"error": "Case not found"}), 404
    case = {**case_document.to_dict(), "id": case_document.id}

    today = today_sgt()
    others = [
        {**snapshot.to_dict(), "id": snapshot.id}
        for snapshot in db.collection(lifecycle.CASES).where("status", "==", "open").stream()
        if snapshot.id != case["id"]
    ]
    suggestions = []
    available = db.collection(lifecycle.COLLECTION).where("status", "==", "available")
    for document in available.stream():
        item = _item(document)
        if lifecycle.ineligible_reason(item, case, today):
            continue
        result = suggestion_for(item, case, today)
        # Hidden: an item that fails a hard rule is not shown at all.
        if result is None or result["verdict"] == rules.INELIGIBLE:
            continue
        result = with_contest(result, item, case, others, today)
        suggestions.append({"furniture": lifecycle.view(item, g.user), **result})

    # Groups, in this order: Matches (strong, then the weak ones the page keeps
    # hidden until asked), then Waiting for admin review. The score only ranks
    # within a group, so a good score never lifts an item out of one.
    suggestions.sort(key=rank_key)
    matches = [s for s in suggestions if s["verdict"] == rules.ELIGIBLE]
    strong = [s for s in matches if not s["weak"]][:SUGGESTION_LIMIT]
    weak = [s for s in matches if s["weak"]][:SUGGESTION_LIMIT]
    review = [s for s in suggestions if s["verdict"] == rules.NEEDS_REVIEW][:SUGGESTION_LIMIT]

    # Then items held for someone else that this case could take once they are
    # free: offered as "join the waitlist" (Figma flow), after the available ones.
    queued = []
    cases_by_id = {other["id"]: other for other in others}
    shown_by_category = {}
    for suggestion in matches:
        key = category_key(suggestion["furniture"])
        shown_by_category[key] = shown_by_category.get(key, 0) + 1
    taken = db.collection(lifecycle.COLLECTION).where(
        "status", "in", list(lifecycle.ACTIVE_MATCH_STATUSES)
    )
    for document in taken.stream():
        item = _item(document)
        match = lifecycle.active_match(item)
        # Only the case holding the item is left out: the same worker's other
        # cases may queue for it.
        if match.get("caseId") == case["id"]:
            continue
        if any(entry.get("caseId") == case["id"] for entry in lifecycle.waitlist(item)):
            continue
        if lifecycle.ineligible_reason(item, case, today, ignore_status=True):
            continue
        # Scored as it would be once it is free again.
        result = suggestion_for({**item, "status": "available"}, case, today)
        if result is None or result["verdict"] != rules.ELIGIBLE:
            continue
        # A more urgent case with nothing else suitable may ask for a swap instead.
        swap = item.get("status") == "matched" and lifecycle.swap_blocker(
            item, case, cases_by_id.get(match.get("caseId")), shown_by_category.get(category_key(item), 0)
        ) is None
        queued.append({"furniture": lifecycle.view(item, g.user), **result, "waitlist": True,
                       "swapAvailable": swap})
    queued.sort(key=rank_key)

    return jsonify(strong + weak + review + queued[:WAITLIST_SUGGESTION_LIMIT])


def suggestion_for(item, case, today):
    """The score plus the verdict and its checks, or None when the item is no
    candidate at all (scoring.score_match's hard constraints)."""
    result = score_match(item, case, today)
    if result is None:
        return None
    return {**result, **rules.evaluate(item, case, today)}


def _priority(case):
    return PRIORITY_RANK.get(case.get("priority") or "standard", PRIORITY_RANK["standard"])


def contested_penalty(item, case, others, today):
    """(ranking points off, note) when an open case more urgent than this one
    could also take the item as a strong match: CONTESTED_PENALTY per priority
    step to the most urgent such case. (0, None) otherwise. The more urgent
    case's own list is not touched."""
    steps = 0
    for other in others:
        gap = _priority(case) - _priority(other)
        if gap <= steps or lifecycle.ineligible_reason(item, other, today):
            continue
        result = suggestion_for(item, other, today)
        if result and result["verdict"] == rules.ELIGIBLE and not result["weak"]:
            steps = gap
    if not steps:
        return 0, None
    return CONTESTED_PENALTY * steps, "Also a good match for a more urgent case"


def with_contest(result, item, case, others, today):
    penalty, note = contested_penalty(item, case, others, today)
    if not penalty:
        return result
    return {**result, "contestedPenalty": penalty,
            "checks": result["checks"] + [{**rules.check("contested", rules.ELIGIBLE, note), "rankPenalty": penalty}]}


def rank_key(suggestion):
    """Verdict first, then score (higher first), less ranking points for each
    household preference the item does not meet, for no transport on either
    side, and for a more urgent case that could also take it. The shown score
    is unchanged."""
    return (
        rules.ORDER[suggestion["verdict"]],
        -(suggestion["score"] - rules.rank_penalty(suggestion["checks"]) - suggestion.get("rankPenalty", 0)),
    )


@matching_bp.post("/clarify")
@require_auth({"social_worker", "admin"}, require_approval=True)
def ask_donor():
    """SC-19: send the donor the question a Needs review check raised (one the
    donor has to answer, such as "Is this fridge halal?"). The check clears by
    itself once the donor answers, because the rules run again on every load."""
    body = request.get_json(silent=True) or {}
    furniture_id, case_id, rule_name = body.get("furnitureId"), body.get("caseId"), body.get("rule")
    if not all(isinstance(value, str) and value for value in (furniture_id, rule_name)):
        return jsonify({"error": "furnitureId and rule are required"}), 400
    if g.user.get("role") != "admin":
        return jsonify({"error": "Only an admin asks the donor"}), 403

    db = get_db()
    reference = db.collection(lifecycle.COLLECTION).document(furniture_id)
    snapshot = reference.get()
    if not snapshot.exists:
        return jsonify({"error": "Not found"}), 404
    item = _item(snapshot)
    today = today_sgt()
    if isinstance(case_id, str) and case_id:
        case_document = db.collection(lifecycle.CASES).document(case_id).get()
        if not case_document.exists:
            return jsonify({"error": "Not found"}), 404
        cases = [{**case_document.to_dict(), "id": case_document.id}]
    else:
        cases = _open_cases(db)
    now = datetime.now(timezone.utc)
    try:
        entry = lifecycle.clarification_request(
            item, rules.admin_questions(item, cases, today), rule_name, g.user, now
        )
    except lifecycle.LifecycleError as error:
        return jsonify({"error": error.message}), error.status_code

    batch = db.batch()
    batch.update(reference, {"clarifications": firestore.ArrayUnion([entry]), "updatedAt": now})
    batch.set(
        db.collection(lifecycle.OUTBOX).document(),
        lifecycle.outbox_entry(
            "clarification_request", furniture_id, item.get("donorId"), now, question=entry["question"]
        ),
    )
    batch.commit()
    return jsonify(entry), 201


def _open_cases(db):
    return [{**snapshot.to_dict(), "id": snapshot.id}
            for snapshot in db.collection(lifecycle.CASES).where("status", "==", "open").stream()]


@matching_bp.get("/reviews")
@require_auth({"admin"})
def review_queue():
    """The admin's queue: every available or pending listing with an open admin
    question (rules.admin_questions), whether about the item itself or raised by
    an open case. Each question says whether it was already sent to the donor."""
    db = get_db()
    today = today_sgt()
    cases = _open_cases(db)
    out = []
    listings = db.collection(lifecycle.COLLECTION).where("status", "in", ["available", "pending_review"])
    for snapshot in listings.stream():
        item = _item(snapshot)
        questions = rules.admin_questions(item, cases, today)
        if not questions:
            continue
        sent = {entry.get("rule") for entry in item.get("clarifications") or [] if not entry.get("answeredAt")}
        out.append({
            "furniture": lifecycle.view(item, g.user),
            "questions": [{"rule": q["rule"], "reason": q["reason"], "signoff": q.get("signoff", False),
                           "sent": q["rule"] in sent} for q in questions],
        })
    return jsonify(out)


@matching_bp.get("/ended")
@require_auth({"social_worker", "admin"}, require_approval=True)
def my_ended_matches():
    """The caller's matches that ended recently (cancelled by the donor, lapsed,
    released, sent back), so "Your matches" can show them as cancelled."""
    now = datetime.now(timezone.utc)
    query = get_db().collection(lifecycle.COLLECTION).where(
        "endedMatchUids", "array_contains", g.user["uid"]
    )
    out = []
    for snapshot in query.limit(100).stream():
        item = _item(snapshot)
        ended = lifecycle.ended_matches_for(item, g.user["uid"], now)
        if not ended:
            continue
        view = lifecycle.view(item, g.user)
        out.append({"furniture": {key: view.get(key) for key in ("id", "title", "category", "photos", "status")},
                    "ended": ended})
    out.sort(key=lambda row: row["ended"][0]["at"] or "", reverse=True)
    return jsonify(out)


def next_available(items, case, today):
    """The earliest date an item this case needs may become free: when a held
    item's connection window closes, or a listed item's available-from date.
    None when nothing is expected."""
    dates = []
    for item in items:
        if need_for(item, case) is None:
            continue
        if item.get("status") in lifecycle.ACTIVE_MATCH_STATUSES:
            if lifecycle.active_match(item).get("caseId") == case.get("id"):
                continue
            connect_by = lifecycle.active_match(item).get("connectBy")
            if connect_by and not lifecycle.is_connected(item) and hasattr(connect_by, "date"):
                dates.append(connect_by.date())
        elif item.get("status") == "available":
            available = (item.get("collection") or {}).get("availableFrom")
            try:
                day = datetime.strptime(available, "%Y-%m-%d").date() if isinstance(available, str) else None
            except ValueError:
                day = None
            if day and day > today:
                dates.append(day)
    return min(dates).isoformat() if dates else None


@matching_bp.get("/next-available")
@require_auth({"social_worker", "admin"})
def next_available_for_case():
    """{"nextAvailable": date or None} for the no-match page."""
    case_id = request.args.get("caseId")
    if not case_id:
        return jsonify({"error": "caseId is required"}), 400
    db = get_db()
    case_document = db.collection(lifecycle.CASES).document(case_id).get()
    case = {**(case_document.to_dict() or {}), "id": case_document.id}
    if not case_document.exists or (
        g.user.get("role") != "admin" and case.get("socialWorkerId") != g.user["uid"]
    ):
        return jsonify({"error": "Case not found"}), 404
    items = [
        _item(snapshot) for snapshot in db.collection(lifecycle.COLLECTION).where(
            "status", "in", ["available", *lifecycle.ACTIVE_MATCH_STATUSES]
        ).stream()
    ]
    return jsonify({"nextAvailable": next_available(items, case, today_sgt())})


@matching_bp.get("/waitlist")
@require_auth({"social_worker", "admin"}, require_approval=True)
def my_waitlist():
    """The items the caller is queued for, with their place in the queue."""
    query = get_db().collection(lifecycle.COLLECTION).where(
        "waitlistUids", "array_contains", g.user["uid"]
    )
    out = []
    for snapshot in query.limit(100).stream():
        item = _item(snapshot)
        view = lifecycle.view(item, g.user)
        view["waitlistCaseIds"] = [
            entry.get("caseId") for entry in lifecycle.waitlist(item)
            if entry.get("socialWorkerId") == g.user["uid"]
        ]
        out.append(view)
    return jsonify(out)
