import { Link } from "react-router-dom";

import Button from "../../common/components/Button";
import Card from "../../common/components/Card";
import { CONDITION_LABELS } from "../../common/dto/FurnitureDTO";
import type { Suggestion } from "../../common/dto/MatchDTO";
import { useFurnitureAction } from "../../common/hooks/useFurnitureAction";

// rules.NOT_CHECKED in backend/app/rules.py.
const NOT_CHECKED = "record created before this question existed";

// backend/app/scoring.py criteria names, for "Not scored".
const NOT_SCORED_LABELS: Record<string, string> = {
  size: "size",
  proximity: "distance",
  urgency: "donor's date",
  ready: "availability date",
};

type Props = {
  suggestion: Suggestion;
  caseId: string;
  rank?: number;
  // False until the social worker has saved their organisation and WhatsApp number.
  canRequest: boolean;
  onRequested: () => void;
  onFailed: (message: string) => void;
};

export default function MatchCard({
  suggestion,
  caseId,
  rank,
  canRequest,
  onRequested,
  onFailed,
}: Props) {
  const item = suggestion.furniture;
  const { run, pending } = useFurnitureAction(item, onRequested);
  const checks = suggestion.checks ?? [];
  const open = checks.filter((check) => check.verdict !== "eligible");
  // Rules an older record never asked about: one line, not one per rule.
  const notChecked = checks.filter(
    (check) => check.verdict === "eligible" && check.reason.includes(NOT_CHECKED),
  );
  const notes = checks.filter(
    (check) => check.verdict === "eligible" && !check.reason.includes(NOT_CHECKED),
  );
  // Waiting for an admin to check something about the item: the server
  // refuses the request until the admin has cleared it.
  const waitingForAdmin = suggestion.verdict === "needs_review";
  const notEligible = suggestion.verdict === "ineligible";

  const photo =
    item.photos?.find((candidate) => candidate.isPrimary) ?? item.photos?.[0];
  const size = item.dimensionsCm;
  const dimensions =
    size?.width != null && size?.depth != null && size?.height != null
      ? `${size.width} × ${size.depth} × ${size.height} cm`
      : null;

  // Notes that place the item lower in the list (no numbers shown).
  const rankedLower = [
    ...checks.filter((check) => (check.rankPenalty ?? 0) > 0).map((check) => check.reason),
    ...((suggestion.rankPenalty ?? 0) > 0 ? ["no transport on either side"] : []),
  ];
  const canSwap =
    Boolean(suggestion.swapAvailable) && !notEligible && item.allowedActions.includes("request_swap");

  async function request(action: "join_waitlist" | "accept_match" | "request_swap") {
    const failure = await run(action, { caseId });
    if (failure) onFailed(failure);
  }

  return (
    <Card className="match-card">
      {photo && (
        <img
          src={photo.url}
          alt={item.title}
          className="furniture-card-image"
        />
      )}

      <div className="match-card-header">
        <div>
          {rank && <span className="muted-text">Recommendation #{rank}</span>}

          <h2>{item.title}</h2>
        </div>

        {suggestion.urgent && (
          <span className="pill pill-warning">Urgent</span>
        )}

        {waitingForAdmin && <span className="pill pill-warning">Waiting for admin</span>}

        {notEligible && <span className="pill pill-danger">Not eligible</span>}

        {suggestion.weak && !notEligible && (
          <span className="pill pill-warning">Weak match</span>
        )}

        <span className="status">
          {Math.round(suggestion.score)}% fit
        </span>
      </div>

      <p className="muted-text">
        {[
          CONDITION_LABELS[item.condition] ?? item.condition,
          item.location?.district,
          dimensions,
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>

      <div className="match-score">
        <div
          className="match-score-fill"
          style={{
            width: `${Math.min(
              Math.max(suggestion.score, 0),
              100,
            )}%`,
          }}
        />
      </div>

      {suggestion.fit != null && suggestion.feasibility != null && suggestion.fitMax != null && (
        <p className="muted-text">
          Fit {suggestion.fit}/{suggestion.fitMax} · Delivery {suggestion.feasibility}/
          {suggestion.feasibilityMax}
          {suggestion.notScored && suggestion.notScored.length > 0 && (
            <> · Not scored (no data): {suggestion.notScored.map((key) => NOT_SCORED_LABELS[key] ?? key).join(", ")}</>
          )}
        </p>
      )}

      {suggestion.missingDemerit ? (
        <p className="muted-text">
          −{suggestion.missingDemerit} for missing details: {(suggestion.missingFields ?? []).join(", ")}
        </p>
      ) : null}

      {open.length > 0 && (
        <div>
          <span className="muted-text">
            {notEligible ? "Why it can't be requested" : "An admin is checking"}
          </span>

          <ul className="match-reasons">
            {open.map((check) => (
              <li key={check.rule + check.reason}>
                {check.reason}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Eligible checks with something worth knowing: no action needed. */}
      {notes.length > 0 && (
        <div>
          <span className="muted-text">
            {notEligible ? "Notes" : "By requesting you accept"}
          </span>
          <ul className="match-reasons">
            {notes.map((check) => (
              <li key={check.rule + check.reason}>{check.reason}</li>
            ))}
          </ul>
        </div>
      )}

      {notChecked.length > 0 && (
        <p className="muted-text">
          Not checked ({notChecked.map((check) => check.reason.match(/\(([^)]+)\)/)?.[1] ?? check.rule).join(", ")}):
          record created before these questions existed.
        </p>
      )}

      {rankedLower.length > 0 && (
        <p className="muted-text">Ranked lower: {rankedLower.join("; ")}</p>
      )}

      {waitingForAdmin && (
        <p className="muted-text">
          Waiting for an admin to check the points above with the donor. You can request it once they have.
        </p>
      )}

      {suggestion.reasons.length > 0 && (
        <div>
          <span className="muted-text">Why it matched</span>

          <ul className="match-reasons">
            {suggestion.reasons.map((reason) => (
              <li key={reason}>
                {reason}
              </li>
            ))}
          </ul>
        </div>
      )}

      {suggestion.waitlist && (
        <p className="muted-text">
          Already requested for another household
          {item.waitlistLength ? ` · ${item.waitlistLength} waiting` : ""}. Join
          the waitlist and your case is matched automatically if it becomes free.
        </p>
      )}

      {canSwap && (
        <p className="muted-text">
          Your case is more urgent and nothing else suitable is available. You can
          ask the social worker holding it to hand it over; their case goes first
          in line if it comes back.
        </p>
      )}

      <div className="actions">
        {/* The button comes from the server's allowedActions. */}
        {suggestion.waitlist && !notEligible && item.allowedActions.includes("join_waitlist") && (
          <Button
            type="button"
            disabled={pending || !canRequest || waitingForAdmin}
            title={canRequest ? undefined : "Save your organisation and WhatsApp number first"}
            onClick={() => request("join_waitlist")}
          >
            {pending ? "Joining..." : "Join waitlist"}
          </Button>
        )}

        {canSwap && (
          <Button
            type="button"
            className="secondary"
            disabled={pending || !canRequest || waitingForAdmin}
            title={canRequest ? undefined : "Save your organisation and WhatsApp number first"}
            onClick={() => request("request_swap")}
          >
            {pending ? "Asking..." : "Request a swap"}
          </Button>
        )}

        {suggestion.waitlist && item.swapRequestedByMe && (
          <span className="pill">Swap requested</span>
        )}

        {!suggestion.waitlist && !notEligible && item.allowedActions.includes("accept_match") && (
          <Button
            type="button"
            disabled={pending || !canRequest || waitingForAdmin}
            title={canRequest ? undefined : "Save your organisation and WhatsApp number first"}
            onClick={() => request("accept_match")}
          >
            {pending ? "Requesting..." : "Request this item"}
          </Button>
        )}

        {/* A held item's page is only open to its parties. */}
        {!suggestion.waitlist && (
          <Link
            className="button secondary"
            to={`/furniture/${item.id}`}
          >
            Review furniture
          </Link>
        )}
      </div>
    </Card>
  );
}
