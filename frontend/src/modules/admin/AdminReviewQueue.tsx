// The admin's review queue: every listing with an open admin question
// (backend/app/matching.py review_queue, rules.admin_questions). Social
// workers cannot request these items until the question is cleared: by the
// donor's answer, or (a reported condition) by the admin's sign-off on the
// listing below.

import { useCallback, useEffect, useState } from "react";

import { api, ApiError } from "../../common/api";
import Button from "../../common/components/Button";
import Card from "../../common/components/Card";
import type { ReviewEntry } from "../../common/dto/MatchDTO";

export default function AdminReviewQueue() {
  const [entries, setEntries] = useState<ReviewEntry[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setError(null);
      setEntries(await api<ReviewEntry[]>("/api/matches/reviews"));
    } catch {
      setError("Couldn't load the review queue. Try refreshing.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function ask(furnitureId: string, rule: string) {
    setSending(`${furnitureId}:${rule}`);
    try {
      await api("/api/matches/clarify", {
        method: "POST",
        body: JSON.stringify({ furnitureId, rule }),
      });
    } catch (failure) {
      if (!(failure instanceof ApiError && failure.message.includes("already been asked"))) {
        setError(failure instanceof Error ? failure.message : "Couldn't send the question.");
      }
    } finally {
      setSending(null);
      void load();
    }
  }

  return (
    <Card className="admin-panel admin-panel-fullwidth">
      <div className="admin-panel-header">
        <div>
          <h2>Items waiting for review</h2>
          <p className="muted-text">
            Social workers see these as "Waiting for admin review" and cannot request them until each
            question is cleared.
          </p>
        </div>
        <span className="pill">{entries.length} waiting</span>
      </div>

      {error && <p className="error">{error}</p>}
      {entries.length === 0 && !error && <p className="muted-text">Nothing to review.</p>}

      <ul className="match-reasons">
        {entries.map(({ furniture, questions }) => (
          <li key={furniture.id}>
            <strong>{furniture.title}</strong>{" "}
            <span className="muted-text">({furniture.category}, {furniture.status})</span>
            <ul>
              {questions.map((question) => (
                <li key={question.rule}>
                  {question.reason}{" "}
                  {question.signoff ? (
                    <span className="muted-text">· Sign off on the listing below</span>
                  ) : question.sent ? (
                    <span className="muted-text">· Question sent to the donor</span>
                  ) : (
                    <Button
                      type="button"
                      className="secondary"
                      disabled={sending !== null}
                      onClick={() => ask(furniture.id, question.rule)}
                    >
                      {sending === `${furniture.id}:${question.rule}` ? "Sending..." : "Ask the donor"}
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </Card>
  );
}
