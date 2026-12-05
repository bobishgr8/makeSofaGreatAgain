import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../../common/api";
import Button from "../../common/components/Button";
import {
  ConditionIssueFields,
  issueAnswersError,
  issueDetails,
  NO_ISSUE_ANSWERS,
  type IssueAnswers,
} from "../../common/conditionIssues";
import { CONDITION_RISK_QUESTION } from "../../common/donationSpec";
import { useFormConfig } from "../../app/FormConfigContext";
import type { Clarification, FurnitureView } from "../../common/dto/FurnitureDTO";

// SC-19: questions social workers sent the donor before they can request the
// item (POST /api/matches/clarify). Answering saves details[field]; the server
// marks the question answered and the match check runs again on the next load.
export default function ClarificationsCard({
  item,
  onChange,
}: {
  item: FurnitureView;
  onChange: (updated: FurnitureView) => void;
}) {
  const open = (item.clarifications ?? []).filter((entry) => !entry.answeredAt);
  if (open.length === 0) return null;

  return (
    <section className="donor-item-details">
      <header>
        <h2>ReFurbish has a question</h2>
      </header>
      {open.map((entry) => (
        <Question key={entry.rule + entry.askedAt} item={item} entry={entry} onChange={onChange} />
      ))}
    </section>
  );
}

function Question({
  item,
  entry,
  onChange,
}: {
  item: FurnitureView;
  entry: Clarification;
  onChange: (updated: FurnitureView) => void;
}) {
  const [answer, setAnswer] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [issueAnswers, setIssueAnswers] = useState<IssueAnswers>(NO_ISSUE_ANSWERS);
  const { conditionIssueTextMax } = useFormConfig();
  const field = entry.field;
  // "Yes" to the stains question also asks what kind of issue it is.
  const issueFollowUp =
    field !== null && field === CONDITION_RISK_QUESTION[item.category] && answer === "Yes";
  const issueError = issueFollowUp ? issueAnswersError(issueAnswers, conditionIssueTextMax) : "";

  async function save() {
    if (!field) return;
    const value = entry.options ? answer : Number(answer);
    setSaving(true);
    setError(null);
    try {
      const updated = await api<FurnitureView>(`/api/furniture/${item.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          details: {
            ...(item.details ?? {}),
            [field]: value,
            ...(issueFollowUp ? issueDetails(issueAnswers) : {}),
          },
        }),
      });
      onChange(updated);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Couldn't save your answer.");
    } finally {
      setSaving(false);
    }
  }

  const valid = (entry.options ? answer !== "" : Number(answer) > 0) && !issueError;

  return (
    <div className="form-field">
      <strong>{entry.question}</strong>

      {!field ? (
        // Answered by changing the listing itself (measurements, photos).
        <p>
          You can answer by{" "}
          <Link to={`/donor/furniture/${item.id}/edit`}>editing your donation</Link>.
        </p>
      ) : entry.options ? (
        <div>
          {entry.options.map((option) => (
            <label key={option}>
              <input
                type="radio"
                name={`answer-${entry.rule}`}
                checked={answer === option}
                onChange={() => setAnswer(option)}
              />{" "}
              {option}
            </label>
          ))}
        </div>
      ) : (
        <label>
          <span>Height in cm</span>{" "}
          <input
            type="number"
            min={1}
            inputMode="numeric"
            value={answer}
            onChange={(event) => setAnswer(event.target.value)}
          />
        </label>
      )}

      {issueFollowUp && <ConditionIssueFields value={issueAnswers} onChange={setIssueAnswers} />}
      {issueError && <p className="hint">{issueError}</p>}

      {field && (
        <Button type="button" disabled={!valid || saving} onClick={save}>
          {saving ? "Saving..." : "Send answer"}
        </Button>
      )}

      {error && <p className="error-text">{error}</p>}
    </div>
  );
}
