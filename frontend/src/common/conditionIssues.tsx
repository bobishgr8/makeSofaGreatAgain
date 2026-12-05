// The follow-up questions when a donor answers "Yes" to the bed / sofa
// stains, odours, mould and pests question, and the "Reported: ..." line shown
// wherever the item is shown. The issue types and their classes come from the
// server (backend/app/rules.py CONDITION_ISSUES via /api/config); the server
// also re-checks every answer (backend/app/validation.py condition_issue_errors).

import { useFormConfig } from "../app/FormConfigContext";
import FormField from "./components/FormField";
import { todaySgt } from "./dates";
import { CONDITION_RISK_QUESTION } from "./donationSpec";


const PESTS = "pests";

export type IssueAnswers = {
  types: string[];
  text: string;
  treatment: string;
  treatedOn: string;
};

export const NO_ISSUE_ANSWERS: IssueAnswers = { types: [], text: "", treatment: "", treatedOn: "" };

// Does this category's stains question have the answer "Yes"?
export function reportsIssue(category: string, details: Record<string, unknown>) {
  const question = CONDITION_RISK_QUESTION[category];
  return Boolean(question) && details[question] === "Yes";
}

// The first problem with the answers, or "" when they are complete.
export function issueAnswersError(answers: IssueAnswers, textMax: number): string {
  if (answers.types.length === 0) return "Choose what kind of issue it is.";
  if (!answers.text.trim()) return "Describe the issue.";
  if (answers.text.length > textMax) return `Describe the issue in up to ${textMax} characters.`;
  if (answers.types.includes(PESTS)) {
    if (!answers.treatment) return "Say whether the pests were treated.";
    if (answers.treatment === "treated" && (!answers.treatedOn || answers.treatedOn > todaySgt()))
      return "Give the date the pests were treated.";
  }
  return "";
}

// The answers as the details keys the server stores.
export function issueDetails(answers: IssueAnswers): Record<string, string | string[]> {
  const details: Record<string, string | string[]> = {
    conditionIssues: answers.types,
    conditionIssueText: answers.text.trim(),
  };
  if (answers.types.includes(PESTS)) {
    details.pestTreatment = answers.treatment;
    if (answers.treatment === "treated") details.pestTreatedOn = answers.treatedOn;
  }
  return details;
}

export function ConditionIssueFields({
  value,
  onChange,
}: {
  value: IssueAnswers;
  onChange: (value: IssueAnswers) => void;
}) {
  const { conditionIssues, conditionIssueTextMax, pestTreatment } = useFormConfig();

  function toggle(type: string, on: boolean) {
    const types = on ? [...value.types, type] : value.types.filter((t) => t !== type);
    onChange({ ...value, types });
  }

  return (
    <div className="wide">
      <fieldset className="choice-field">
        <legend>What kind of issue? Tick all that apply.</legend>
        {conditionIssues.map((issue) => (
          <label key={issue.value}>
            <input
              type="checkbox"
              checked={value.types.includes(issue.value)}
              onChange={(event) => toggle(issue.value, event.target.checked)}
            />{" "}
            {issue.label}
          </label>
        ))}
      </fieldset>
      <FormField label={`Describe it (up to ${conditionIssueTextMax} characters)`}>
        <textarea
          value={value.text}
          maxLength={conditionIssueTextMax}
          placeholder="For example: small stain on one cushion"
          onChange={(event) => onChange({ ...value, text: event.target.value })}
          required
        />
      </FormField>
      {value.types.includes(PESTS) && (
        <fieldset className="choice-field">
          <legend>Have the pests been treated?</legend>
          {pestTreatment.map((option) => (
            <label key={option.value}>
              <input
                type="radio"
                name="pestTreatment"
                checked={value.treatment === option.value}
                onChange={() => onChange({ ...value, treatment: option.value })}
              />{" "}
              {option.label}
            </label>
          ))}
          {value.treatment === "treated" && (
            <FormField label="Date treated">
              <input
                type="date"
                max={todaySgt()}
                value={value.treatedOn}
                onChange={(event) => onChange({ ...value, treatedOn: event.target.value })}
                required
              />
            </FormField>
          )}
        </fieldset>
      )}
    </div>
  );
}

type ReportedItem = {
  details?: Record<string, unknown> | null;
  conditionReview?: { note?: string } | null;
};

// "Reported: small stain or mark: 'on one cushion'", or nothing when the
// donor reported no issue. Shown on every card and page that shows the item.
export function ReportedIssue({ item }: { item: ReportedItem }) {
  const { conditionIssues, pestTreatment } = useFormConfig();
  const details = item.details ?? {};
  const types = Array.isArray(details.conditionIssues) ? (details.conditionIssues as string[]) : [];
  const text = typeof details.conditionIssueText === "string" ? details.conditionIssueText : "";
  if (types.length === 0 && !text) return null;

  const shortLabel = new Map(conditionIssues.map((issue) => [issue.value, issue.short]));
  const labels = types.map((type) => shortLabel.get(type) ?? type).join(", ") || "an issue";
  let treatment = "";
  if (types.includes(PESTS)) {
    const option = pestTreatment.find((entry) => entry.value === details.pestTreatment);
    treatment =
      details.pestTreatment === "treated" && details.pestTreatedOn
        ? ` (pests treated on ${String(details.pestTreatedOn)})`
        : ` (pests: ${option ? option.label.toLowerCase() : "treatment not confirmed"})`;
  }
  const note = item.conditionReview?.note;

  return (
    <p className="reported-issue">
      <strong>Reported:</strong> {labels}
      {text ? `: "${text}"` : ""}
      {treatment}
      {note ? (
        <>
          {" "}
          <em>Admin checked: "{note}"</em>
        </>
      ) : null}
    </p>
  );
}
