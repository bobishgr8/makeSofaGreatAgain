// The condition ticks (PRD EPIC 1 Annex A 5b) and their pest-treatment
// follow-up, and the "Reported: ..." line shown wherever the item is shown.
// The issue types and their classes come from the server
// (backend/app/rules.py CONDITION_ISSUES via /api/config); the server also
// re-checks every answer (backend/app/validation.py condition_issue_errors).
//
// Today's form asks the ticks of every item, with "None of the above"; the
// remarks are the item's conditionNotes. A clarification on an older bed or
// sofa listing asks the old Yes/No question, then the ticks and a description.

import { useFormConfig } from "../app/FormConfigContext";
import FormField from "./components/FormField";
import MultiSelectDropdown from "./components/MultiSelectDropdown";
import SelectField from "./components/SelectField";
import { todaySgt } from "./dates";
import { CONDITION_ISSUE_FALLBACK, CONDITION_RISK_QUESTION, NO_ISSUES, NO_ISSUES_LABEL } from "./donationSpec";


const PESTS = "pests";

export type IssueAnswers = {
  types: string[];
  text: string;
  treatment: string;
  treatedOn: string;
};

export const NO_ISSUE_ANSWERS: IssueAnswers = { types: [], text: "", treatment: "", treatedOn: "" };

// Does this category's old stains question have the answer "Yes"?
export function reportsIssue(category: string, details: Record<string, unknown>) {
  const question = CONDITION_RISK_QUESTION[category];
  return Boolean(question) && details[question] === "Yes";
}

// Has the donor ticked any issue (not "None of the above")?
export function hasTickedIssue(types: readonly string[]) {
  return types.some((type) => type !== NO_ISSUES);
}

// The first problem with the answers, or "" when they are complete.
// `withText`: the clarification's own description box (the form uses the remarks).
export function issueAnswersError(answers: IssueAnswers, textMax: number, withText = true): string {
  if (answers.types.length === 0) return withText ? "Choose what kind of issue it is." : "Tick any condition issues, or None of the above.";
  if (withText && !answers.text.trim()) return "Describe the issue.";
  if (withText && answers.text.length > textMax) return `Describe the issue in up to ${textMax} characters.`;
  if (answers.types.includes(PESTS)) {
    if (!answers.treatment) return "Say whether the pests were treated.";
    if (answers.treatment === "treated" && (!answers.treatedOn || answers.treatedOn > todaySgt()))
      return "Give the date the pests were treated.";
  }
  return "";
}

// The answers as the details keys the server stores.
export function issueDetails(answers: IssueAnswers, withText = true): Record<string, string | string[]> {
  const details: Record<string, string | string[]> = { conditionIssues: answers.types };
  if (withText) details.conditionIssueText = answers.text.trim();
  if (answers.types.includes(PESTS)) {
    details.pestTreatment = answers.treatment;
    if (answers.treatment === "treated") details.pestTreatedOn = answers.treatedOn;
  }
  return details;
}

export function ConditionIssueFields({
  value,
  onChange,
  withText = true,
}: {
  value: IssueAnswers;
  onChange: (value: IssueAnswers) => void;
  // false on the donor form: "None of the above" is offered and the remarks
  // box is the form's own (Annex A 5c).
  withText?: boolean;
}) {
  const { conditionIssues, conditionIssueTextMax, pestTreatment } = useFormConfig();
  const issues = conditionIssues.length ? conditionIssues : CONDITION_ISSUE_FALLBACK;
  const options = withText ? issues : [...issues, { value: NO_ISSUES, label: NO_ISSUES_LABEL }];

  return (
    <div className="wide">
      <MultiSelectDropdown
        label={withText ? "What kind of issue? Choose all that apply." : "Tick the following if there are any"}
        value={value.types}
        options={options}
        exclusive={withText ? undefined : NO_ISSUES}
        onChange={(types) => onChange({ ...value, types })}
      />
      {withText && (
        <FormField label={`Describe it (up to ${conditionIssueTextMax} characters)`}>
          <textarea
            value={value.text}
            maxLength={conditionIssueTextMax}
            placeholder="For example: small stain on one cushion"
            onChange={(event) => onChange({ ...value, text: event.target.value })}
            required
          />
        </FormField>
      )}
      {value.types.includes(PESTS) && (
        <>
          <SelectField
            label="Have the pests been treated?"
            value={value.treatment}
            options={pestTreatment}
            onChange={(treatment) => onChange({ ...value, treatment })}
            required
          />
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
        </>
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
  const types = Array.isArray(details.conditionIssues)
    ? (details.conditionIssues as string[]).filter((type) => type !== NO_ISSUES)
    : [];
  const text = typeof details.conditionIssueText === "string" ? details.conditionIssueText : "";
  if (types.length === 0 && !text) return null;

  const shortLabel = new Map(conditionIssues.map((issue) => [issue.value, issue.short]));
  const labels = types.map((type) => shortLabel.get(type) ?? type.replace(/_/g, " ")).join(", ") || "an issue";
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
