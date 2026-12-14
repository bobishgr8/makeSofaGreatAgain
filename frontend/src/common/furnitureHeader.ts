// The item header and sub-header, and the details table, of the individual
// furniture page (PRD EPIC 1 Annex B, Table 1). The donor form's preview, the
// donor's cards and the furniture pages all use them.
//
// itemHeader mirrors backend/app/headers.py item_header, which stores the
// listing's title; this copy is for the live preview before anything is saved.

import { formatDate } from "./dates";
import { CONDITION_LABELS } from "./dto/FurnitureDTO";
import { HALAL_QUESTION, OTHERS, specFor } from "./donationSpec";

type Answers = Record<string, string | number | boolean | string[] | undefined | null>;

export type HeaderItem = {
  title?: string;
  category?: string;
  categories?: string[];
  subcategory?: string | null;
  brand?: string | null;
  modelNumber?: string | null;
  description?: string | null;
  details?: Answers | null;
  condition?: string;
  conditionNotes?: string | null;
  usage?: { years?: number; months?: number } | null;
  dimensionsCm?: { width?: number; length?: number; depth?: number; height?: number } | null;
  location?: { district?: string } | null;
  safety?: { petHousehold?: unknown; smokingHousehold?: unknown } | null;
  collection?: { disassembly?: string } | null;
  expectedDeliveryDate?: string | null;
  private?: { pickupAddress?: string; postalCode?: string } | null;
};

export const DASH = "—";

function text(value: unknown): string {
  if (typeof value === "number") return String(value);
  return typeof value === "string" ? value.trim() : "";
}

function materials(details: Answers, key = "material", otherKey = "materialOther"): string {
  const raw = details[key];
  const values = Array.isArray(raw) ? raw : raw ? [String(raw)] : [];
  return values
    .map((value) => (value === OTHERS ? text(details[otherKey]) || OTHERS : value))
    .filter(Boolean)
    .join(" / ");
}

function withUnit(value: unknown, unit: string) {
  const shown = text(value);
  return shown && shown !== "Not sure" ? `${shown} ${unit}` : "";
}

const CATEGORY_NAMES: Record<string, string> = {
  washing_machine: "washing machine / dryer",
  fridge: "fridge",
  sofa: "sofa",
  table: "table",
  chair: "chair",
  bed: "bed",
  storage: "storage",
  standing_fan: "standing fan",
};

function headerParts(item: HeaderItem): string[] {
  const details = item.details ?? {};
  const brand = text(item.brand);
  const kind = text(item.subcategory);
  switch (item.category) {
    case "washing_machine":
      return [brand, kind, withUnit(details.capacityKg, "kg")];
    case "fridge":
      return [brand, kind, withUnit(details.capacityLitres, "litres")];
    case "sofa":
      return [brand, kind, materials(details), text(details.seats)];
    case "table": {
      const persons = text(details.persons);
      return [kind, materials(details), persons ? `for ${persons}` : ""];
    }
    case "chair": {
      const count = text(details.numberOfChairs);
      return [kind, materials(details), count ? `${count} unit${count === "1" ? "" : "s"}` : ""];
    }
    case "bed":
      return [kind, text(details.bedFrameType), text(details.mattressSize)];
    case "storage":
      return [kind, materials(details)];
    case "standing_fan":
      return [brand, "Standing fan"];
    default:
      return [brand, kind];
  }
}

// "Panasonic, Front Load, 8 kg" (Annex B Item Header).
export function itemHeader(item: HeaderItem): string {
  const title = headerParts(item).filter(Boolean).join(", ");
  if (title.length >= 3) return title.slice(0, 120);
  return item.title || `Pre-loved ${CATEGORY_NAMES[item.category ?? ""] ?? "furniture item"}`;
}

// "Good condition, Halal, Deliver by 12 Dec 2026" (Annex B Item Sub-Header).
export function itemSubHeader(item: HeaderItem): string {
  const parts = [item.condition ? CONDITION_LABELS[item.condition] ?? item.condition : ""];
  if (item.category === "fridge") parts.push(text(item.details?.halal));
  if (item.expectedDeliveryDate) parts.push(`Deliver by ${formatDate(item.expectedDeliveryDate)}`);
  return parts.filter(Boolean).join(", ");
}

export function usageText(usage: HeaderItem["usage"]): string {
  if (!usage) return "";
  const years = usage.years ?? 0;
  const months = usage.months ?? 0;
  const parts = [];
  if (years) parts.push(`${years} year${years === 1 ? "" : "s"}`);
  if (months) parts.push(`${months} month${months === 1 ? "" : "s"}`);
  return parts.join(" ") || "Less than a month";
}

export function dimensionsText(dims: HeaderItem["dimensionsCm"]): string {
  if (!dims) return "";
  const parts = (
    [["W", dims.width], ["L", dims.length], ["D", dims.depth], ["H", dims.height]] as const
  ).filter(([, value]) => value);
  return parts.length ? `${parts.map(([axis, value]) => `${value} (${axis})`).join(" × ")} cm` : "";
}

function environmentText(item: HeaderItem): string {
  const answer = (value: unknown) => (value === "yes" || value === true ? "yes" : value === "no" ? "no" : "");
  const pets = answer(item.safety?.petHousehold);
  const smoke = answer(item.safety?.smokingHousehold);
  const parts = [
    pets === "no" ? "Pet-free" : pets === "yes" ? "Pets in household" : "",
    smoke === "no" ? "Smoke-free" : smoke === "yes" ? "Smoking household" : "",
  ];
  return parts.filter(Boolean).join(", ");
}

export type DetailRow = { label: string; value: string };

// The Annex B details table: every row the category lists, a dash where the
// donor left an optional answer blank.
export function annexDetails(item: HeaderItem, conditionIssueLabels: Map<string, string>): DetailRow[] {
  const details = item.details ?? {};
  const category = item.category ?? "";
  const questions = new Map(
    [...specFor(category).questions, HALAL_QUESTION].map((question) => [question.key, question]),
  );
  const answer = (key: string) => {
    const value = details[key];
    if (Array.isArray(value)) {
      const question = questions.get(key);
      return question?.otherKey ? materials(details, key, question.otherKey) : value.join(", ");
    }
    const shown = text(value);
    const unit = questions.get(key)?.unit;
    return shown && unit && shown !== "Not sure" ? `${shown} ${unit}` : shown;
  };
  const issues = Array.isArray(details.conditionIssues) ? (details.conditionIssues as string[]) : [];
  const ticked = issues.filter((issue) => issue !== "none").map((issue) => conditionIssueLabels.get(issue) ?? issue);

  const rows: Array<[string, string]> = [["Type", text(item.subcategory)]];
  const has = (key: string) => questions.has(key);
  rows.push(["Brand", text(item.brand)]);
  rows.push(["Item description", text(item.description)]);
  if (["washing_machine", "fridge", "standing_fan"].includes(category))
    rows.push(["Model number", text(item.modelNumber)]);
  if (has("energyTicks")) rows.push(["Energy efficiency", answer("energyTicks")]);
  if (has("material")) rows.push(["Material", answer("material")]);
  if (has("seats")) rows.push(["Number of seats", answer("seats")]);
  if (has("persons")) rows.push(["Good for", answer("persons")]);
  if (has("numberOfChairs")) rows.push(["Number of chairs", answer("numberOfChairs")]);
  if (category === "bed") {
    rows.push(["Bed frame type", answer("bedFrameType")]);
    rows.push(["Headboard", answer("headboard")]);
    rows.push(["Bed frame material", answer("frameMaterial")]);
    rows.push(["Mattress size", answer("mattressSize")]);
    rows.push(["Mattress material", answer("mattressMaterial")]);
  }
  rows.push(["Dimensions", dimensionsText(item.dimensionsCm)]);
  if (has("capacityKg")) rows.push(["Capacity", answer("capacityKg")]);
  if (has("capacityLitres")) rows.push(["Capacity", answer("capacityLitres")]);
  rows.push(["Used for", usageText(item.usage)]);
  rows.push(["Donor's household environment", environmentText(item)]);
  rows.push(["Overall condition", item.condition ? CONDITION_LABELS[item.condition] ?? item.condition : ""]);
  rows.push(["Condition issues", issues.includes("none") ? "None" : ticked.join(", ")]);
  rows.push(["Condition remarks", text(item.conditionNotes)]);
  if (has("working")) rows.push(["Working normally?", answer("working")]);
  rows.push(["Halal or non-halal?", answer("halal")]);
  if (has("warranty")) {
    const years = text(details.warrantyYears);
    rows.push(["Warranty", answer("warranty") + (details.warranty === "Yes" && years ? `, ${years} years left` : "")]);
  }
  if (has("disassembly")) rows.push(["Assembly", [answer("disassembly"), answer("instructions") && `Instructions: ${answer("instructions")}`].filter(Boolean).join(". ")]);
  if (category === "table" && text(item.subcategory) === "Dining Set") {
    const count = text(details.chairsCount);
    rows.push(["Comes with chairs?", answer("comesWithChairs") + (details.comesWithChairs === "Yes" && count ? `, ${count} chairs` : "")]);
  }
  rows.push(["Pickup location", item.private?.pickupAddress || text(item.location?.district)]);
  if (item.private) rows.push(["Postal code", text(item.private.postalCode)]);
  rows.push(["Deliver by", item.expectedDeliveryDate ? formatDate(item.expectedDeliveryDate) : ""]);
  return rows.map(([label, value]) => ({ label, value: value || DASH }));
}
