import { useEffect, useId, useRef, useState } from "react";

import type { SelectOption } from "./SelectField";

function optionValue(option: SelectOption) {
  return typeof option === "string" ? option : option.value;
}

function optionLabel(option: SelectOption) {
  return typeof option === "string" ? option : option.label;
}

// A tick-all-that-apply question as a dropdown: a closed button showing what is
// chosen, opening a list of tick boxes. Used where a question allows more than
// one answer (categories, materials, condition issues), since a native
// <select multiple> is hard to use on a phone.
//
// `exclusive` is an option that cannot be ticked with any other ("None of the
// above"): ticking it clears the rest, and ticking another clears it.
export default function MultiSelectDropdown({
  label,
  value,
  options,
  onChange,
  placeholder = "Choose all that apply",
  exclusive,
  max,
  hint,
}: {
  label: string;
  value: string[];
  options: readonly SelectOption[];
  onChange: (value: string[]) => void;
  placeholder?: string;
  exclusive?: string;
  max?: number;
  hint?: string;
}) {
  const [open, setOpen] = useState(false);
  const wrapper = useRef<HTMLDivElement>(null);
  const listId = useId();
  const labelId = useId();

  useEffect(() => {
    if (!open) return;
    function close(event: MouseEvent | KeyboardEvent) {
      if (event instanceof KeyboardEvent) {
        if (event.key === "Escape") setOpen(false);
        return;
      }
      if (wrapper.current && !wrapper.current.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  function toggle(option: string, on: boolean) {
    let next: string[];
    if (!on) next = value.filter((entry) => entry !== option);
    else if (option === exclusive) next = [option];
    else next = [...value.filter((entry) => entry !== exclusive), option];
    if (max && next.length > max) return;
    // Keep the order of the options list, so the first chosen stays first
    // only where order matters to the caller (it passes its own order).
    onChange(next);
  }

  const labels = new Map(options.map((option) => [optionValue(option), optionLabel(option)]));
  const summary = value.length === 0
    ? placeholder
    : value.length <= 2
      ? value.map((entry) => labels.get(entry) ?? entry).join(", ")
      : `${value.length} selected`;

  return (
    <div className="form-field multi-select" ref={wrapper}>
      <span id={labelId}>{label}</span>
      <button
        type="button"
        className={`multi-select-button${value.length ? "" : " empty"}`}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        aria-labelledby={labelId}
        onClick={() => setOpen((current) => !current)}
      >
        <span>{summary}</span>
        <span aria-hidden="true">▾</span>
      </button>
      {open && (
        <div className="multi-select-list" id={listId} role="listbox" aria-multiselectable="true">
          {options.map((option) => {
            const key = optionValue(option);
            const checked = value.includes(key);
            return (
              <label key={key} className="multi-select-option" role="option" aria-selected={checked}>
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={(event) => toggle(key, event.target.checked)}
                />
                {optionLabel(option)}
              </label>
            );
          })}
        </div>
      )}
      {hint && <small className="field-hint">{hint}</small>}
    </div>
  );
}
