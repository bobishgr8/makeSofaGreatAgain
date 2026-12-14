# Architecture

## Furniture matching

Matching connects two banks: furniture that donors submit (`furniture` collection) and cases that social workers create (`cases` collection, each with a list of `needs`). Suggestions are worked out on each request and never stored. A match only exists once a social worker requests an item.

### Suggestion pipeline

`GET /api/matches/suggestions?caseId=` in `backend/app/matching.py` (`suggest_matches`):

1. Reads every item with `status == "available"`. Items are `pending_review` until an admin approves them.
2. Drops items that fail `lifecycle.ineligible_reason(item, case, today)` (`backend/app/lifecycle.py`). This is the one definition of eligibility, shared with the request guard. An item is dropped when:
   - it is not `available`
   - the case is not `open`
   - the item was released or rematched away from this case before (`declinedCaseIds`)
   - the item's category is not one of the case's needs (`scoring.need_for`: exact, case-insensitive match; the donor and case forms pick from the same `categoryLabels` list in `config.py`)
   - the case already has a match or a delivery for the item's category (`fulfilment` / `delivered`, one item per category per case)

   Item-level checks (size, access, condition…) are not filters here: they give a verdict in `rules.evaluate` (Eligible / Needs review / Not eligible), so the item is still shown with its reasons.
3. Runs the rules (`rules.evaluate`, worst verdict wins) and the score (`scoring.score_match`, ranking only), then returns the groups: Matches (strong, then weak), Needs review, Not eligible, up to `SUGGESTION_LIMIT` (10) each.

The endpoint needs a signed-in `social_worker` or `admin`. It does not check social worker approval or case ownership. Requesting an item (`accept_match`, `lifecycle._guard_accept_match`) still requires an approved social worker who owns the case and has an organisation and WhatsApp number on their profile.

The delivery date is not a filter: items are never dropped or withdrawn for being near or past `expectedDeliveryDate`. The category match is deliberately simple for now; a comparison of more fields between the donor and case forms is planned.

### Scoring (`backend/app/scoring.py`)

Pure, standard library only. `score_match` returns `score`, `fit` and `feasibility` (adding up to `score`), `fitMax`, `feasibilityMax`, `scoreBreakdown`, `weights`, `notScored`, `reasons`, `urgent` and `weak`. Only structured form fields are used.

The tunable numbers are loaded by `backend/app/matching_settings.py` from a private settings file (see the README); the committed `matching_settings.example.json` holds placeholders.

`weak` marks a match shown only behind the "show weaker matches" reveal. `urgent` is true on the donor's delivery date itself, with the reason "Last day for donation". Items past the date get "Past the donor's delivery date".

`matching.suggest_matches` returns strong matches first, then weak ones, up to `SUGGESTION_LIMIT` (10) of each, in one list.

`backend/app/config.py` `NEIGHBOURHOODS` and `scoring.NEIGHBOURHOOD_CENTROIDS` must list the same neighbourhoods (checked by `test_every_neighbourhood_has_a_centre`).

### Frontend

- `frontend/src/modules/matching/MatchList.tsx` calls the suggestions endpoint for the selected case. It shows strong matches, and a "Show N weaker matches" button reveals the weak ones. With no strong matches it says so and still offers the button.
- `frontend/src/modules/matching/MatchCard.tsx` shows the score, the fit and delivery parts, the reasons, an `Urgent` pill when `suggestion.urgent` is true and a `Weak match` pill when `suggestion.weak` is true (both `pill pill-warning`).
- `frontend/src/common/dto/MatchDTO.ts` `Suggestion` mirrors the `score_match` output, including optional `fit`, `feasibility`, `weak`, `weights` and `urgent`.
- `frontend/src/modules/socialWorkers/CaseForm.tsx`: the Lift access select starts on an empty "Choose one" option, so the social worker has to answer.

### Match lifecycle (`backend/app/lifecycle.py` `TRANSITIONS`)

`available` > `accept_match` (social worker) > `matched` > `connect` (donor, within `CONNECT_DAYS` = 5) > `arrange_delivery` > `to_deliver` > `confirm_logistics` (social worker) > `in_delivery` > `complete_delivery` (either side) > `delivered`. A match is successful only at `delivered`, which moves the category from the case's `fulfilment` to `delivered`.

Rematch, release and cancel delivery return the item to `available` and add the case to `declinedCaseIds`. A donor who does not connect in time is lapsed to `withdrawn` by `lapse_overdue`.

### Scheduler endpoint

`POST /api/internal/expire` (`backend/app/internal.py`) runs `lifecycle.lapse_overdue` only and returns `{"lapsed": [...]}`. It is disabled unless `INTERNAL_SCHEDULER_TOKEN` is set, and no scheduler calls it yet. The path keeps its old name. `NO_MATCH_REASON` stays in `lifecycle.py` for items withdrawn by the old expiry rule.
