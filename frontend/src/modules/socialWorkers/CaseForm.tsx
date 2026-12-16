import { useMemo, useState } from "react";
import type { ReactNode } from "react";
import { useNavigate } from "react-router-dom";

import { api, ApiError } from "../../common/api";
import { useFormConfig } from "../../app/FormConfigContext";
import {
  ACCESS,
  BED_SIZES,
  DESK_USES,
  DIFFICULTIES,
  DOOR_TYPES,
  DRYER_TYPES,
  FOOD_USE,
  FRAME_DESIGNS,
  FRIDGE_PRESETS,
  HOUSEHOLD_RULES,
  LAUNDRY_USERS,
  MATTRESS_CM,
  OPENING_ROOM_CM,
  OPENINGS,
  OTHERS,
  OTHER_REQUIREMENT_MAX,
  REASON_MAX,
  SPACE_BASIS,
  STORAGE_OPENING,
  SUBTYPES,
  SUBTYPE_OTHER_MAX,
  TABLE_SHAPES,
  TALL_STORAGE,
  TWO_DOOR_STYLES,
  TYPICAL_CM,
  WASHER_ALLOWANCE,
  YES_NO_UNSURE,
  isSized,
  netSpace,
  questionsFor,
  subtypeLabel,
  suggestedKg,
  washerPreset,
} from "../../common/caseSpec";
import type { Option, Size } from "../../common/caseSpec";
import { formatDate, todaySgt } from "../../common/dates";

import Button from "../../common/components/Button";
import FormField from "../../common/components/FormField";
import MultiSelectDropdown from "../../common/components/MultiSelectDropdown";
import SelectField from "../../common/components/SelectField";
import SizingCalculator from "./SizingCalculator";

import "../furniture/FurnitureForm.css";
import "./CaseForm.css";

// PRD EPIC 5a: the social worker's request, in five steps. The questions and
// answers are in common/caseSpec.ts (mirroring backend/app/case_spec.py); what
// each means for matching is in backend/app/rules.py.
const STEPS = ["Item", "Household needs", "Space", "Delivery", "Review"] as const;
type Step = (typeof STEPS)[number];
type Draft = Record<string, string>;
type Reference = { size: Size; label: string } | null;

const PRIORITIES: Option[] = [
  ["standard", "Standard"],
  ["high", "High"],
  ["urgent", "Urgent"],
];

const EMPTY: Draft = {
  category: "", subtype: "", subtypeOther: "", quantity: "1", reason: "",
  // Household needs
  laundryUsers: "", highVolume: "", loadMin: "", loadMax: "", powerSocket: "", waterInlet: "", drainage: "",
  dryerType: "", dryerVentReady: "", litresMin: "", litresMax: "", twoDoorStyle: "", foodUse: "",
  seatsMin: "", sleepers: "", tableShape: "", deskUse: "", chairsNeeded: "", surfaceHeightCm: "",
  bedSize: "", bedWidth: "", bedLength: "", existingWidth: "", existingLength: "", frameDesign: "",
  opening: "", wallAnchor: "", petFree: "not_needed", smokeFree: "not_needed", otherRequirement: "",
  partialAcceptable: "",
  // Space
  measured: "yes", basis: "net", width: "", depth: "", height: "", roomToOpen: "", roomToOpenCm: "",
  // Delivery
  doorType: "", clearWidth: "", clearHeight: "", access: "", floor: "", block: "", street: "", unit: "",
  postalCode: "", deliverBy: "", district: "", transport: "no", priority: "standard",
};
// Kept when the item changes: they are about the home, not the item.
const DELIVERY_KEYS = ["doorType", "clearWidth", "clearHeight", "access", "floor", "block", "street", "unit",
  "postalCode", "deliverBy", "district", "transport", "priority", "reason", "quantity"];

const asSelect = (options: Option[]) => options.map(([value, label]) => ({ value, label }));
const labelOf = (options: Option[], value: string) => options.find(([key]) => key === value)?.[1] ?? value;
// A blank number field is "not given" (undefined), never 0.
const num = (value: string) => (value.trim() === "" ? undefined : Number(value));
const fridgeKey = (draft: Draft) =>
  draft.subtype === "two_door" ? (draft.twoDoorStyle === "side_by_side" ? "side_by_side" : "top_bottom") : draft.subtype;

export default function CaseForm() {
  const navigate = useNavigate();
  const { config, categoryLabels, neighbourhoods } = useFormConfig();
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [alternatives, setAlternatives] = useState<string[]>([]);
  const [difficulties, setDifficulties] = useState<string[]>([]);
  const [step, setStep] = useState(0);
  const [tried, setTried] = useState<Set<number>>(new Set());
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const set = (key: string) => (value: string) => setDraft((current) => ({ ...current, [key]: value }));
  const input = (key: string) => ({
    value: draft[key],
    onChange: (event: { target: { value: string } }) => set(key)(event.target.value),
  });

  const { category, subtype } = draft;
  const asks = useMemo(() => questionsFor(category, subtype), [category, subtype]);
  const sized = Boolean(category) && category !== OTHERS && isSized(category);
  const choseOthers = category === OTHERS;
  const isBed = category === "bed";
  const dining = category === "table" && (subtype === "dining_table" || subtype === "dining_set");
  // The site's categories the request form has questions for (the donor
  // form's catch-all "other" is this form's "Something else").
  const categoryOptions: Option[] = [
    ...Object.entries(categoryLabels)
      .filter(([key]) => key in SUBTYPES)
      .map(([key, label]): Option => [key, label.charAt(0).toUpperCase() + label.slice(1)]),
    [OTHERS, "Something else"],
  ];
  const subtypeOptions = SUBTYPES[category] ?? [];
  const kgGuide = suggestedKg(draft.laundryUsers, draft.highVolume);

  const chooseCategory = (value: string) => {
    setDraft((current) => ({
      ...EMPTY,
      ...Object.fromEntries(DELIVERY_KEYS.map((key) => [key, current[key]])),
      category: value,
      subtype: value === "standing_fan" ? "standing_fan" : "",
    }));
    setAlternatives([]);
  };
  const chooseSubtype = (value: string) => {
    setDraft((current) => ({
      ...current,
      subtype: value,
      opening: category === "storage" ? STORAGE_OPENING[value] ?? "" : current.opening,
    }));
    setAlternatives((current) => current.filter((other) => other !== value));
  };
  // "None" and "Not sure" can't be ticked with anything else.
  const chooseDifficulties = (next: string[]) => {
    const exclusive = ["none", "not_sure"];
    const added = next.find((value) => !difficulties.includes(value));
    if (added && exclusive.includes(added)) setDifficulties([added]);
    else setDifficulties(next.filter((value) => !exclusive.includes(value)));
  };

  // The space as the calculator draws it.
  const space: Partial<Size> = { width: num(draft.width), depth: num(draft.depth), height: isBed ? undefined : num(draft.height) };
  const reference = referenceItem(draft);
  const net = netSpace(category, subtype, space, draft.basis);
  const chairs = dining ? Number(draft.chairsNeeded || draft.seatsMin || 0) : 0;
  const roomInFront =
    draft.roomToOpen === "yes" || draft.roomToOpen === "no"
      ? num(draft.roomToOpenCm) ?? OPENING_ROOM_CM[category] ?? null
      : null;

  const problems = (index: number): string => {
    const name: Step = STEPS[index];
    if (name === "Item") {
      if (!category) return "Choose the item the household needs";
      if (choseOthers) return "We can't take requests for other items yet";
      if (!subtype) return "Choose the type";
      if (subtype === OTHERS && !draft.subtypeOther.trim()) return "Say what type of item it is";
      if (!(Number(draft.quantity) >= 1)) return "Enter how many are needed";
      if (!draft.reason.trim()) return "Say why the household needs it";
      return "";
    }
    if (name === "Household needs") {
      if (!category || choseOthers) return "Choose the item first";
      if (asks.has("L01") && !draft.laundryUsers) return "Choose how many people use the machine";
      const [loadMin, loadMax] = [num(draft.loadMin), num(draft.loadMax)];
      if (loadMin && loadMax && loadMin > loadMax) return "The load range is the wrong way round";
      const [litresMin, litresMax] = [num(draft.litresMin), num(draft.litresMax)];
      if (litresMin && litresMax && litresMin > litresMax) return "The fridge size range is the wrong way round";
      if (asks.has("F03") && !draft.foodUse) return "Answer the food-use question";
      if (asks.has("S01") && !(Number(draft.seatsMin) >= 1)) return "Enter how many people use it at once";
      if (asks.has("B01") && !draft.bedSize) return "Choose the bed size";
      if (draft.bedSize === "custom" && !(num(draft.bedWidth) && num(draft.bedLength))) return "Enter the custom bed size";
      if (asks.has("ST01") && !draft.opening) return "Choose how it should open";
      return "";
    }
    if (name === "Space") {
      if (!category || choseOthers) return "Choose the item first";
      if (!sized || draft.measured === "no") return "";
      if (!(space.width && space.depth)) return `Enter the width and ${isBed ? "length" : "depth"} of the space`;
      if (Object.values(net).some((size) => size !== undefined && size <= 0)) {
        return "The space is too small once the clearance is taken off";
      }
      return "";
    }
    if (name === "Delivery") {
      if (draft.doorType === "others" && !num(draft.clearWidth)) return "Measure the doorway's clear width";
      if (!draft.access) return "Say how to get to the home";
      if (!difficulties.length) return "Tick any delivery difficulties, or None";
      if (!draft.block.trim() || !draft.street.trim()) return "Enter the block and street";
      if (!/^\d{6}$/.test(draft.postalCode.trim())) return "Enter a six-digit postal code";
      if (!draft.deliverBy) return "Choose the date it is needed by";
      if (draft.deliverBy < todaySgt()) return "The needed-by date cannot be in the past";
      return "";
    }
    return "";
  };
  const before = STEPS.slice(0, -1).map((_, index) => problems(index));
  // Review is done once everything before it is.
  const stepErrors = [...before, before.some(Boolean) ? "Finish the steps above first" : ""];
  const firstIncomplete = stepErrors.findIndex(Boolean);
  const complete = firstIncomplete === -1;

  const goTo = (index: number) => {
    setTried((current) => new Set(current).add(step));
    setStep(index);
    window.scrollTo({ top: 0 });
  };
  const next = () => {
    if (stepErrors[step]) setTried((current) => new Set(current).add(step));
    else goTo(step + 1);
  };

  const submit = async () => {
    if (step !== STEPS.length - 1) {
      goTo(STEPS.length - 1);
      return;
    }
    if (!complete) {
      setTried(new Set(STEPS.map((_, index) => index)));
      return;
    }
    setError("");
    setBusy(true);
    try {
      await api("/api/cases", {
        method: "POST",
        body: JSON.stringify(payload(draft, alternatives, difficulties, asks, config)),
      });
      navigate("/workspace");
    } catch (err) {
      console.error("Failed to create case:", err);
      setError(err instanceof ApiError && err.message ? err.message : "We couldn't create this request. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  const current: Step = STEPS[step];
  const showError = tried.has(step) && stepErrors[step];

  return (
    <main className="donation-page case-page">
      <header className="donation-heading">
        <div>
          <p className="donation-kicker">New request</p>
          <h1>What does the household need?</h1>
          <p>Only what helps find the right item and get it through the door.</p>
        </div>
      </header>

      <nav className="step-tabs" aria-label="Form progress">
        <div className="step-bar" aria-hidden="true">
          <i style={{ width: `${(STEPS.filter((_, index) => !stepErrors[index]).length / STEPS.length) * 100}%` }} />
        </div>
        <ol>
          {STEPS.map((label, index) => (
            <li key={label}>
              <button
                type="button"
                className={`${index === step ? "current" : ""} ${stepErrors[index] ? "" : "done"}`}
                aria-current={index === step ? "step" : undefined}
                onClick={() => goTo(index)}
                disabled={choseOthers && index > 0}
              >
                <span className="step-mark">{stepErrors[index] ? index + 1 : "✓"}</span>
                {label}
              </button>
            </li>
          ))}
        </ol>
      </nav>

      <form className="donation-form case-form" onSubmit={(event) => event.preventDefault()} noValidate>
        {current === "Item" && (
          <section>
            <h2>The item</h2>
            <div className="form-grid">
              <SelectField
                label="What does the household need?"
                value={category}
                options={asSelect(categoryOptions)}
                onChange={chooseCategory}
                required
              />
              {category && !choseOthers && category !== "standing_fan" && (
                <SelectField label="Which type?" value={subtype} options={asSelect(subtypeOptions)} onChange={chooseSubtype} required />
              )}
              {subtype === OTHERS && (
                <FormField label="What type is it?">
                  <input maxLength={SUBTYPE_OTHER_MAX} placeholder="For example, a shoe cabinet" {...input("subtypeOther")} />
                </FormField>
              )}
            </div>

            {choseOthers && (
              <div className="case-callout">
                <h3>We can't take requests for other items yet</h3>
                <p>
                  ReFurbish only matches the items in the list. Our partners may be able to help with other furniture
                  or household goods.
                </p>
                <Button type="button" className="secondary" disabled title="Coming soon">
                  Message our partner on WhatsApp (coming soon)
                </Button>
              </div>
            )}

            {category && !choseOthers && (
              <div className="form-grid">
                {subtype && subtype !== OTHERS && subtypeOptions.length > 2 && (
                  <MultiSelectDropdown
                    label="Would the household also accept another type? (optional)"
                    value={alternatives}
                    options={asSelect(subtypeOptions.filter(([value]) => value !== subtype && value !== OTHERS))}
                    onChange={setAlternatives}
                    placeholder="Only the type chosen"
                    hint="Items of these types are offered too."
                  />
                )}
                <FormField label="How many are needed?">
                  <input type="number" min="1" max="20" step="1" {...input("quantity")} />
                </FormField>
                <FormField label="Why does the household need it?">
                  <textarea
                    rows={3}
                    maxLength={REASON_MAX}
                    placeholder="A mother and two children moving into a rental flat with no beds"
                    {...input("reason")}
                  />
                  <small className="field-hint">
                    {draft.reason.length}/{REASON_MAX}. Shown on the public wishlist without names, so keep it general.
                  </small>
                </FormField>
              </div>
            )}
          </section>
        )}

        {current === "Household needs" && (
          <section>
            <h2>What it must do for the household</h2>
            {(!category || choseOthers) && <p>Choose the item first.</p>}
            <div className="form-grid">
              {asks.has("L01") && (
                <SelectField label="How many people will use the machine?" value={draft.laundryUsers} options={asSelect(LAUNDRY_USERS)} onChange={set("laundryUsers")} required />
              )}
              {asks.has("L01") && (
                <SelectField label="Does the household do a lot of laundry (babies, work clothes)?" value={draft.highVolume} options={asSelect(YES_NO_UNSURE)} onChange={set("highVolume")} />
              )}
              {asks.has("L02") && (
                <Range
                  label="Load size wanted (kg, optional)"
                  min={draft.loadMin}
                  max={draft.loadMax}
                  onMin={set("loadMin")}
                  onMax={set("loadMax")}
                  hint={kgGuide ? `Suggested for this household: ${kgGuide[0]}–${kgGuide[1]} kg.` : "Leave blank if any size will do."}
                  onSuggest={
                    kgGuide
                      ? () => setDraft((d) => ({ ...d, loadMin: String(kgGuide[0]), loadMax: String(kgGuide[1]) }))
                      : undefined
                  }
                />
              )}
              {asks.has("L05") && (
                <SelectField label="Dryer type" value={draft.dryerType} options={asSelect(DRYER_TYPES)} onChange={set("dryerType")} />
              )}
              {asks.has("L05") && (
                <SelectField label="Is there ventilation or a drain for the dryer?" value={draft.dryerVentReady} options={asSelect(YES_NO_UNSURE)} onChange={set("dryerVentReady")} />
              )}
              {asks.has("L03") && (
                <SelectField label="Is there a power socket where it will go?" value={draft.powerSocket} options={asSelect(YES_NO_UNSURE)} onChange={set("powerSocket")} />
              )}
              {asks.has("L04") && (
                <SelectField label="Is there a water tap for it?" value={draft.waterInlet} options={asSelect(YES_NO_UNSURE)} onChange={set("waterInlet")} />
              )}
              {asks.has("L04") && (
                <SelectField label="Is there a drain for it?" value={draft.drainage} options={asSelect(YES_NO_UNSURE)} onChange={set("drainage")} />
              )}

              {asks.has("F01") && (
                <Range
                  label="Fridge size wanted (litres, optional)"
                  min={draft.litresMin}
                  max={draft.litresMax}
                  onMin={set("litresMin")}
                  onMax={set("litresMax")}
                  hint={fridgeHint(draft)}
                />
              )}
              {asks.has("F02") && (
                <SelectField label="Two-door style" value={draft.twoDoorStyle} options={asSelect(TWO_DOOR_STYLES)} onChange={set("twoDoorStyle")} />
              )}
              {asks.has("F03") && (
                <SelectField
                  label="Must it only have been used for halal food?"
                  value={draft.foodUse}
                  options={asSelect(FOOD_USE)}
                  onChange={set("foodUse")}
                  required
                  hint="Uses the donor's own answer, not a certification. If they haven't said, the team asks them."
                />
              )}

              {asks.has("S01") && (
                <FormField label={category === "table" ? "How many people use it at once?" : "How many people sit on it at once?"}>
                  <input type="number" min="1" max="20" step="1" {...input("seatsMin")} />
                </FormField>
              )}
              {asks.has("S04") && (
                <FormField label="How many people sleep on it? (optional)">
                  <input type="number" min="1" max="6" step="1" {...input("sleepers")} />
                </FormField>
              )}
              {asks.has("T01") && (
                <FormField label="How many dining chairs are needed with it?">
                  <input type="number" min="0" max="20" step="1" placeholder="0 if none" {...input("chairsNeeded")} />
                </FormField>
              )}
              {asks.has("T02") && subtype === "study_desk" && (
                <SelectField label="What will the desk be used for?" value={draft.deskUse} options={asSelect(DESK_USES)} onChange={set("deskUse")} />
              )}
              {asks.has("T02") && subtype !== "study_desk" && (
                <SelectField label="Table shape" value={draft.tableShape} options={asSelect(TABLE_SHAPES)} onChange={set("tableShape")} />
              )}
              {asks.has("H01") && (
                <FormField label="Height of the table or counter it goes with (cm, optional)">
                  <input type="number" min="1" max="150" {...input("surfaceHeightCm")} />
                </FormField>
              )}

              {asks.has("B01") && (
                <SelectField label="Bed size" value={draft.bedSize} options={asSelect(BED_SIZES)} onChange={set("bedSize")} required />
              )}
              {draft.bedSize === "custom" && (
                <Pair label="Custom size (cm)" first={["bedWidth", "Width"]} second={["bedLength", "Length"]} input={input} />
              )}
              {asks.has("B02") && (
                <Pair
                  label={
                    subtype === "bed_frame_only"
                      ? "Size of the mattress the household has (cm, optional)"
                      : "Size of the bed frame the household has (cm, optional)"
                  }
                  first={["existingWidth", "Width"]}
                  second={["existingLength", "Length"]}
                  input={input}
                />
              )}
              {asks.has("B03") && (
                <SelectField label="Bed frame design" value={draft.frameDesign} options={asSelect(FRAME_DESIGNS)} onChange={set("frameDesign")} />
              )}

              {asks.has("ST01") && (
                <SelectField label="How should it open?" value={draft.opening} options={asSelect(OPENINGS)} onChange={set("opening")} required />
              )}
              {asks.has("ST02") && TALL_STORAGE.includes(subtype) && (
                <SelectField
                  label="Can it be secured to the wall?"
                  value={draft.wallAnchor}
                  options={asSelect(YES_NO_UNSURE)}
                  onChange={set("wallAnchor")}
                  hint="Tall storage can tip over; this matters most with young children."
                />
              )}

              {asks.has("Q06") && (
                <SelectField
                  label="Pet-free home needed?"
                  value={draft.petFree}
                  options={asSelect(HOUSEHOLD_RULES)}
                  onChange={set("petFree")}
                  hint="For allergies. Required hides items from homes with pets."
                />
              )}
              {asks.has("Q06") && (
                <SelectField label="Smoke-free home needed?" value={draft.smokeFree} options={asSelect(HOUSEHOLD_RULES)} onChange={set("smokeFree")} />
              )}
              {(Number(draft.quantity) > 1 || Number(draft.chairsNeeded) > 0 || subtype === "bed_frame_and_mattress") && (
                <SelectField
                  label="Would part of it help (fewer than asked, or one part)?"
                  value={draft.partialAcceptable}
                  options={asSelect([["yes", "Yes"], ["no", "No, it must be complete"]])}
                  onChange={set("partialAcceptable")}
                />
              )}
              {category && !choseOthers && (
                <FormField label="Anything else essential? (optional)">
                  <input maxLength={OTHER_REQUIREMENT_MAX} placeholder="Something the item must have or do" {...input("otherRequirement")} />
                </FormField>
              )}
            </div>
          </section>
        )}

        {current === "Space" && (
          <section>
            <h2>The space it must fit</h2>
            {!sized ? (
              <p>{category === "standing_fan" ? "A standing fan needs no measuring." : "Choose the item first."}</p>
            ) : (
              <>
                <div className="form-grid">
                  <SelectField
                    label="Has the space been measured?"
                    value={draft.measured}
                    options={asSelect([["yes", "Yes"], ["no", "Not yet"]])}
                    onChange={set("measured")}
                    hint={draft.measured === "no" ? "Matches will be marked “pending verification” until it is." : undefined}
                  />
                  {draft.measured === "yes" && category === "washing_machine" && (
                    <SelectField
                      label="What did you measure?"
                      value={draft.basis}
                      options={asSelect(SPACE_BASIS)}
                      onChange={set("basis")}
                      hint={
                        draft.basis === "gross"
                          ? `We take off ${WASHER_ALLOWANCE.side} cm each side and ${WASHER_ALLOWANCE.rear} cm behind` +
                            (subtype === "top_load" ? `, and ${WASHER_ALLOWANCE.aboveTopLoad} cm above for the lid.` : ".")
                          : undefined
                      }
                    />
                  )}
                </div>
                {draft.measured === "yes" && (
                  <>
                    <div className="form-grid three">
                      <FormField label="Width (cm)">
                        <input type="number" min="1" max="500" inputMode="decimal" {...input("width")} />
                      </FormField>
                      <FormField label={isBed ? "Length (cm)" : "Depth (cm)"}>
                        <input type="number" min="1" max="500" inputMode="decimal" {...input("depth")} />
                      </FormField>
                      {!isBed && (
                        <FormField label="Height (cm, optional)">
                          <input type="number" min="1" max="500" inputMode="decimal" {...input("height")} />
                        </FormField>
                      )}
                    </div>
                    <SizingCalculator
                      category={category}
                      subtype={subtype}
                      space={space}
                      onChange={(key, value) => set(key)(String(value))}
                      basis={draft.basis}
                      reference={reference}
                      chairs={chairs}
                      roomToOpenCm={roomInFront}
                    />
                    {draft.basis === "gross" && category === "washing_machine" && space.width && space.depth && (
                      <p className="field-hint">
                        The machine itself can be up to {[net.width, net.depth, net.height].filter(Boolean).join(" × ")} cm.
                      </p>
                    )}
                  </>
                )}
                {!isBed && category !== "chair" && (
                  <div className="form-grid">
                    <SelectField
                      label="Is there room in front to open or use it?"
                      value={draft.roomToOpen}
                      options={asSelect(YES_NO_UNSURE)}
                      onChange={set("roomToOpen")}
                      hint={OPENING_ROOM_CM[category] ? `Doors and drawers usually need about ${OPENING_ROOM_CM[category]} cm.` : undefined}
                    />
                    {(draft.roomToOpen === "yes" || draft.roomToOpen === "no") && (
                      <FormField label="Room in front (cm, optional)">
                        <input type="number" min="1" max="500" {...input("roomToOpenCm")} />
                      </FormField>
                    )}
                  </div>
                )}
              </>
            )}
          </section>
        )}

        {current === "Delivery" && (
          <section>
            <h2>Getting it to the home</h2>
            <div className="form-grid">
              <SelectField
                label="Front door"
                value={draft.doorType}
                options={asSelect(DOOR_TYPES)}
                onChange={set("doorType")}
                hint="Left blank, the standard HDB door is assumed."
              />
              {(draft.doorType === "others" || draft.doorType === "double") && (
                <Pair
                  label={draft.doorType === "others" ? "Doorway clear opening (cm)" : "Doorway clear opening (cm, optional)"}
                  first={["clearWidth", "Width"]}
                  second={["clearHeight", "Height"]}
                  input={input}
                />
              )}
              <SelectField label="How do you get to the home?" value={draft.access} options={asSelect(ACCESS)} onChange={set("access")} required />
              {(draft.access === "lift" || draft.access === "no_lift") && (
                <FormField label="Floor (optional)">
                  <input type="number" min="0" max="150" step="1" {...input("floor")} />
                </FormField>
              )}
              <MultiSelectDropdown
                label="Anything that makes delivery hard?"
                value={difficulties}
                options={asSelect(DIFFICULTIES)}
                onChange={chooseDifficulties}
                placeholder="Choose all that apply, or None"
              />
            </div>

            <h3 className="case-subhead">Delivery address</h3>
            <p className="field-hint">Private: only you and the ReFurbish team see it. Never shown to donors or on the wishlist.</p>
            <div className="form-grid">
              <FormField label="Block or house number">
                <input maxLength={20} autoComplete="off" {...input("block")} />
              </FormField>
              <FormField label="Street">
                <input maxLength={120} autoComplete="off" {...input("street")} />
              </FormField>
              <FormField label="Unit (optional)">
                <input maxLength={20} placeholder="#05-123" autoComplete="off" {...input("unit")} />
              </FormField>
              <FormField label="Postal code">
                <input inputMode="numeric" maxLength={6} autoComplete="off" {...input("postalCode")} />
              </FormField>
              <FormField label="Needed by">
                <input type="date" min={todaySgt()} {...input("deliverBy")} />
              </FormField>
              <SelectField label="Priority" value={draft.priority} options={asSelect(PRIORITIES)} onChange={set("priority")} required />
              {config.neighbourhood && (
                <SelectField
                  label="Neighbourhood (shown on the wishlist)"
                  value={draft.district}
                  options={neighbourhoods}
                  onChange={set("district")}
                />
              )}
              {config.delivery && (
                <SelectField
                  label="Can the household arrange transport?"
                  value={draft.transport}
                  options={asSelect([["no", "No"], ["yes", "Yes"]])}
                  onChange={set("transport")}
                />
              )}
            </div>
          </section>
        )}

        {current === "Review" && (
          <section className="case-review">
            <h2>Check the request</h2>
            {review(draft, alternatives, difficulties, asks, reference, net).map(([index, title, rows]) => (
              <div key={title} className="case-review-block">
                <header>
                  <h3>{title}</h3>
                  <button type="button" className="link-button" onClick={() => goTo(index)}>
                    Edit
                  </button>
                </header>
                {stepErrors[index] && <p className="error">{stepErrors[index]}</p>}
                <dl>
                  {rows.map(([label, value]) => (
                    <div key={label}>
                      <dt>{label}</dt>
                      <dd>{value}</dd>
                    </div>
                  ))}
                </dl>
              </div>
            ))}
          </section>
        )}

        {showError && current !== "Review" && <p className="error">{stepErrors[step]}</p>}
        {error && <p className="error">{error}</p>}

        <div className="step-nav">
          {step > 0 ? (
            <Button type="button" className="secondary" onClick={() => goTo(step - 1)}>
              ← Back
            </Button>
          ) : (
            <span />
          )}
          {step < STEPS.length - 1 && (
            <Button type="button" className="secondary" onClick={next} disabled={choseOthers}>
              Continue →
            </Button>
          )}
        </div>
      </form>

      <div className="form-sticky-bar">
        <Button
          type="button"
          onClick={submit}
          disabled={busy || choseOthers || (current === "Review" && !complete)}
          title={complete ? undefined : stepErrors[firstIncomplete]}
        >
          {busy ? "Creating request…" : current === "Review" ? "Create request" : "Review request"}
        </Button>
      </div>
    </main>
  );
}

function Range({
  label,
  min,
  max,
  onMin,
  onMax,
  hint,
  onSuggest,
}: {
  label: string;
  min: string;
  max: string;
  onMin: (value: string) => void;
  onMax: (value: string) => void;
  hint?: string;
  onSuggest?: () => void;
}) {
  return (
    <FormField label={label}>
      <span className="case-pair">
        <input type="number" min="1" aria-label={`${label}: from`} placeholder="From" value={min} onChange={(e) => onMin(e.target.value)} />
        <span aria-hidden="true">to</span>
        <input type="number" min="1" aria-label={`${label}: to`} placeholder="To" value={max} onChange={(e) => onMax(e.target.value)} />
      </span>
      {hint && (
        <small className="field-hint">
          {hint}{" "}
          {onSuggest && (
            <button type="button" className="link-button" onClick={onSuggest}>
              Use this
            </button>
          )}
        </small>
      )}
    </FormField>
  );
}

function Pair({
  label,
  first,
  second,
  input,
}: {
  label: string;
  first: [string, string];
  second: [string, string];
  input: (key: string) => { value: string; onChange: (event: { target: { value: string } }) => void };
}) {
  return (
    <FormField label={label}>
      <span className="case-pair">
        <input type="number" min="1" aria-label={`${label}: ${first[1]}`} placeholder={first[1]} {...input(first[0])} />
        <span aria-hidden="true">×</span>
        <input type="number" min="1" aria-label={`${label}: ${second[1]}`} placeholder={second[1]} {...input(second[0])} />
      </span>
    </FormField>
  );
}

function fridgeHint(draft: Draft) {
  const preset = FRIDGE_PRESETS[fridgeKey(draft)];
  return preset
    ? `A typical ${preset.label.toLowerCase()} fridge holds ${preset.litres[0]}–${preset.litres[1]} litres.`
    : "Leave blank if any size will do.";
}

// A reference item to draw in the calculator: the Annex C presets where there
// are some, otherwise a typical size as a rough guide.
function referenceItem(draft: Draft): Reference {
  const { category, subtype } = draft;
  if (!category || category === OTHERS || !isSized(category)) return null;
  if (category === "washing_machine" && subtype !== "dryer") {
    const kg = num(draft.loadMax) ?? num(draft.loadMin) ?? suggestedKg(draft.laundryUsers, draft.highVolume)?.[1];
    const preset = kg ? washerPreset(kg) : null;
    if (preset && kg) return { size: preset, label: `a ${kg} kg washer` };
  }
  if (category === "fridge") {
    const preset = FRIDGE_PRESETS[fridgeKey(draft)];
    if (preset) {
      const mid = (range: [number, number]) => Math.round((range[0] + range[1]) / 2);
      return {
        size: { width: mid(preset.width), depth: mid(preset.depth), height: mid(preset.height) },
        label: `a typical ${preset.label.toLowerCase()} fridge`,
      };
    }
  }
  if (category === "bed") {
    const size = MATTRESS_CM[draft.bedSize];
    if (size) return { size: { width: size[0], depth: size[1], height: 40 }, label: `a ${draft.bedSize.replace("_", " ")} bed` };
    const [width, length] = [num(draft.bedWidth), num(draft.bedLength)];
    if (draft.bedSize === "custom" && width && length) {
      return { size: { width, depth: length, height: 40 }, label: "a bed of the custom size" };
    }
    return null;
  }
  const typical = TYPICAL_CM[`${category}:${subtype}`] ?? TYPICAL_CM[`${category}:*`];
  if (!typical) return null;
  const name = subtype && subtype !== OTHERS ? (subtypeLabel(category, subtype) ?? "").replace(/ \(.*\)$/, "").toLowerCase() : category.replace("_", " ");
  return { size: typical, label: `a typical ${name} (rough guide)` };
}

type FormConfigValue = ReturnType<typeof useFormConfig>["config"];

// The request as backend/app/cases.py takes it.
function payload(draft: Draft, alternatives: string[], difficulties: string[], asks: Set<string>, config: FormConfigValue) {
  const { category, subtype } = draft;
  const range = (min: string, max: string) =>
    num(min) || num(max) ? { min: num(min) ?? null, max: num(max) ?? null } : null;
  const size = (width: string, length: string) =>
    num(width) || num(length) ? { width: num(width) ?? null, length: num(length) ?? null } : null;
  const blank = (value: string) => value || null;
  const need: Record<string, unknown> = {
    category,
    subtype,
    subtypeOther: subtype === OTHERS ? draft.subtypeOther.trim() : null,
    alternatives,
    quantity: Number(draft.quantity) || 1,
    partialAcceptable: blank(draft.partialAcceptable),
    otherRequirement: draft.otherRequirement.trim() || null,
  };
  if (isSized(category)) {
    need.space = {
      measured: draft.measured === "yes",
      basis: category === "washing_machine" ? draft.basis : "net",
      width: num(draft.width) ?? null,
      depth: num(draft.depth) ?? null,
      height: category === "bed" ? null : num(draft.height) ?? null,
      roomToOpen: blank(draft.roomToOpen),
      roomToOpenCm: num(draft.roomToOpenCm) ?? null,
    };
  }
  if (category === "washing_machine" || category === "fridge") need.mustWork = true;
  if (asks.has("L01")) Object.assign(need, { laundryUsers: blank(draft.laundryUsers), highVolume: blank(draft.highVolume) });
  if (asks.has("L02")) need.loadKg = range(draft.loadMin, draft.loadMax);
  if (asks.has("L03")) need.powerSocket = blank(draft.powerSocket);
  if (asks.has("L04")) Object.assign(need, { waterInlet: blank(draft.waterInlet), drainage: blank(draft.drainage) });
  if (asks.has("L05")) Object.assign(need, { dryerType: blank(draft.dryerType), dryerVentReady: blank(draft.dryerVentReady) });
  if (asks.has("F01")) need.litres = range(draft.litresMin, draft.litresMax);
  if (asks.has("F02")) need.twoDoorStyle = blank(draft.twoDoorStyle);
  if (asks.has("F03")) need.foodUse = blank(draft.foodUse);
  if (asks.has("S01")) need.seatsMin = num(draft.seatsMin) ?? null;
  if (asks.has("S04")) need.sleepers = num(draft.sleepers) ?? null;
  if (asks.has("T01")) need.chairsNeeded = num(draft.chairsNeeded) ?? 0;
  if (asks.has("T02")) {
    Object.assign(need, subtype === "study_desk" ? { deskUse: blank(draft.deskUse) } : { tableShape: blank(draft.tableShape) });
  }
  if (asks.has("H01")) need.surfaceHeightCm = num(draft.surfaceHeightCm) ?? null;
  if (asks.has("B01")) {
    need.bedSize = blank(draft.bedSize);
    if (draft.bedSize === "custom") need.bedSizeCm = size(draft.bedWidth, draft.bedLength);
  }
  if (asks.has("B02")) need.existingSizeCm = size(draft.existingWidth, draft.existingLength);
  if (asks.has("B03")) need.frameDesign = blank(draft.frameDesign);
  if (asks.has("ST01")) need.opening = blank(draft.opening);
  if (asks.has("ST02") && TALL_STORAGE.includes(subtype)) need.wallAnchor = blank(draft.wallAnchor);

  return {
    household: {
      summary: draft.reason.trim(),
      petFree: asks.has("Q06") ? draft.petFree : "not_needed",
      smokeFree: asks.has("Q06") ? draft.smokeFree : "not_needed",
    },
    location: { city: "ReFurbish", district: config.neighbourhood ? draft.district : "" },
    priority: draft.priority,
    delivery: {
      access: draft.access,
      floor: num(draft.floor) ?? null,
      difficulties,
      transportAvailable: config.delivery ? draft.transport === "yes" : false,
      deliverBy: draft.deliverBy,
      address: {
        block: draft.block.trim(),
        street: draft.street.trim(),
        unit: draft.unit.trim() || null,
        postalCode: draft.postalCode.trim(),
      },
      door: {
        type: blank(draft.doorType),
        clearWidthCm: num(draft.clearWidth) ?? null,
        clearHeightCm: num(draft.clearHeight) ?? null,
      },
    },
    needs: [need],
  };
}

// The review screen: [step index, heading, rows].
function review(
  draft: Draft,
  alternatives: string[],
  difficulties: string[],
  asks: Set<string>,
  reference: Reference,
  net: Partial<Size>,
): Array<[number, string, Array<[string, ReactNode]>]> {
  const { category, subtype } = draft;
  const dash = (value: string | undefined | null) => value || "—";
  const pick = (options: Option[], key: string) => (draft[key] ? labelOf(options, draft[key]) : "—");
  const cm = (...sizes: Array<string | number | undefined>) => sizes.filter(Boolean).join(" × ") + " cm";

  const item: Array<[string, ReactNode]> = [["Item", subtypeLabel(category, subtype) ?? dash(category)]];
  if (subtype === OTHERS) item.push(["Type", dash(draft.subtypeOther)]);
  if (alternatives.length) item.push(["Would also accept", alternatives.map((a) => subtypeLabel(category, a)).join(", ")]);
  item.push(["How many", draft.quantity], ["Why", dash(draft.reason)]);

  const needs: Array<[string, ReactNode]> = [];
  if (asks.has("L01")) needs.push(["People using it", pick(LAUNDRY_USERS, "laundryUsers")]);
  if (asks.has("L02") && (draft.loadMin || draft.loadMax)) needs.push(["Load", `${dash(draft.loadMin)}–${dash(draft.loadMax)} kg`]);
  if (asks.has("L05")) needs.push(["Dryer type", pick(DRYER_TYPES, "dryerType")]);
  if (asks.has("L03")) needs.push(["Power socket", pick(YES_NO_UNSURE, "powerSocket")]);
  if (asks.has("L04")) needs.push(["Water tap / drain", `${pick(YES_NO_UNSURE, "waterInlet")} / ${pick(YES_NO_UNSURE, "drainage")}`]);
  if (asks.has("F01") && (draft.litresMin || draft.litresMax)) needs.push(["Fridge size", `${dash(draft.litresMin)}–${dash(draft.litresMax)} litres`]);
  if (asks.has("F02")) needs.push(["Two-door style", pick(TWO_DOOR_STYLES, "twoDoorStyle")]);
  if (asks.has("F03")) needs.push(["Food use", pick(FOOD_USE, "foodUse")]);
  if (asks.has("S01")) needs.push(["People at once", dash(draft.seatsMin)]);
  if (asks.has("S04") && draft.sleepers) needs.push(["Sleeping on it", draft.sleepers]);
  if (asks.has("T01")) needs.push(["Dining chairs", draft.chairsNeeded || "None"]);
  if (asks.has("T02")) {
    needs.push(subtype === "study_desk" ? ["Desk use", pick(DESK_USES, "deskUse")] : ["Shape", pick(TABLE_SHAPES, "tableShape")]);
  }
  if (asks.has("H01") && draft.surfaceHeightCm) needs.push(["Goes with a surface", `${draft.surfaceHeightCm} cm high`]);
  if (asks.has("B01")) {
    needs.push(["Bed size", draft.bedSize === "custom" ? cm(draft.bedWidth, draft.bedLength) : pick(BED_SIZES, "bedSize")]);
  }
  if (asks.has("B02") && (draft.existingWidth || draft.existingLength)) needs.push(["Household has", cm(draft.existingWidth, draft.existingLength)]);
  if (asks.has("B03")) needs.push(["Frame design", pick(FRAME_DESIGNS, "frameDesign")]);
  if (asks.has("ST01")) needs.push(["Opens with", pick(OPENINGS, "opening")]);
  if (asks.has("ST02") && draft.wallAnchor) needs.push(["Secured to the wall", pick(YES_NO_UNSURE, "wallAnchor")]);
  if (asks.has("Q06")) needs.push(["Pet-free / smoke-free", `${pick(HOUSEHOLD_RULES, "petFree")} / ${pick(HOUSEHOLD_RULES, "smokeFree")}`]);
  if (draft.partialAcceptable) needs.push(["Part of it helps", draft.partialAcceptable === "yes" ? "Yes" : "No"]);
  if (draft.otherRequirement) needs.push(["Also essential", draft.otherRequirement]);
  if (!needs.length) needs.push(["Nothing more", "No other questions for this item"]);

  const space: Array<[string, ReactNode]> = [];
  if (!isSized(category)) space.push(["Space", "Not needed"]);
  else if (draft.measured === "no") space.push(["Space", "Not measured yet (matches marked pending verification)"]);
  else {
    const gross = category === "washing_machine" && draft.basis === "gross";
    space.push([gross ? "Gap measured" : "Space", cm(draft.width, draft.depth, category === "bed" ? "" : draft.height)]);
    if (gross) space.push(["Machine up to", cm(net.width, net.depth, net.height)]);
    if (reference) space.push(["Compared with", reference.label]);
  }
  if (draft.roomToOpen) {
    space.push(["Room to open", pick(YES_NO_UNSURE, "roomToOpen") + (draft.roomToOpenCm ? ` (${draft.roomToOpenCm} cm)` : "")]);
  }

  const address = [draft.block && `Blk ${draft.block}`, draft.street, draft.unit, draft.postalCode && `S(${draft.postalCode})`]
    .filter(Boolean)
    .join(" ");
  const delivery: Array<[string, ReactNode]> = [
    ["Front door", draft.doorType ? labelOf(DOOR_TYPES, draft.doorType) : "Standard HDB door assumed"],
  ];
  if (draft.clearWidth) delivery.push(["Doorway", cm(draft.clearWidth, draft.clearHeight)]);
  delivery.push(
    ["Access", pick(ACCESS, "access") + (draft.floor ? `, floor ${draft.floor}` : "")],
    ["Difficulties", difficulties.length ? difficulties.map((d) => labelOf(DIFFICULTIES, d)).join(", ") : "—"],
    ["Address", address || "—"],
    ["Needed by", draft.deliverBy ? formatDate(draft.deliverBy) : "—"],
    ["Priority", labelOf(PRIORITIES, draft.priority)],
  );
  if (draft.district) delivery.push(["Neighbourhood", draft.district]);

  return [
    [0, "Item", item],
    [1, "Household needs", needs],
    [2, "Space", space],
    [3, "Delivery", delivery],
  ];
}
