import FormField from "./FormField";

export type SelectOption = string | { value: string; label: string };

function optionValue(option: SelectOption) {
  return typeof option === "string" ? option : option.value;
}

function optionLabel(option: SelectOption) {
  return typeof option === "string" ? option : option.label;
}

// A single choice as a dropdown with a blank "Choose one" first, the pattern of
// the donor form's "Lift available" question. Every single-choice question in
// the app uses it (PRD: "make the options a dropdown").
export default function SelectField({
  label,
  value,
  options,
  onChange,
  required = false,
  placeholder = "Choose one",
  name,
  disabled,
  hint,
}: {
  label: string;
  value: string;
  options: readonly SelectOption[];
  onChange: (value: string) => void;
  required?: boolean;
  placeholder?: string;
  name?: string;
  disabled?: boolean;
  hint?: string;
}) {
  return (
    <FormField label={label}>
      <select
        name={name}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        required={required}
        disabled={disabled}
      >
        <option value="">{placeholder}</option>
        {options.map((option) => (
          <option key={optionValue(option)} value={optionValue(option)}>
            {optionLabel(option)}
          </option>
        ))}
      </select>
      {hint && <small className="field-hint">{hint}</small>}
    </FormField>
  );
}

export const YES_NO_OPTIONS: readonly SelectOption[] = [
  { value: "yes", label: "Yes" },
  { value: "no", label: "No" },
];
