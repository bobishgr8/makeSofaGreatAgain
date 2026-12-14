// What the donation form asks for each category (PRD EPIC 1: Donor Form,
// Annex A). Category keys match backend/app/categories.py CATEGORY_LABELS. The
// answers to `questions` are stored on the item as `details` (checked by
// backend/app/validation.py validate_furniture); the matcher reads some of them
// (backend/app/rules.py), so their keys and option wording are shared with it.

// The condition scale (Annex A 5a). The server's copy (backend/app/scoring.py
// CONDITIONS, served by /api/config) wins; this is the fallback while it loads
// (backend/tests/test_matching.py keeps the two in step). Older listings may
// hold brand_new / lightly_used / well_used / heavily_used and the like:
// CONDITION_LABELS in FurnitureDTO.ts shows them as the level they map to.
export const CONDITION_OPTIONS = [
  { value: "like_new", label: "Like new", definition: "Used very little, no visible marks" },
  { value: "good", label: "Good condition", definition: "Light signs of use, everything works" },
  { value: "visible_wear", label: "Used with visible wear", definition: "Clearly used, marks or fading, works fully" },
  { value: "minor_defect", label: "Minor defect but still usable", definition: "A small fault or damage that does not stop it being used" },
  { value: "requires_repair", label: "Requires repair", definition: "Needs fixing before it can be used" },
] as const;

// The collect-by date must be at least this many days away (PRD: "minimum 3 days").
// Mirrors MIN_COLLECTION_DAYS in backend/app/furniture.py.
export const MIN_COLLECTION_DAYS = 3;

// Annex A 6: photos per item (backend/app/validation.py MIN_PHOTOS / MAX_PHOTOS).
export const MIN_PHOTOS = 5;
export const MAX_PHOTOS = 8;

// Annex A 2c / 2d and the "Others" free text.
export const BRAND_MAX = 30;
export const OTHER_TEXT_MAX = 30;
export const OTHER_TYPE_MAX = 50;
export const OTHERS = "Others";

export type Details = Record<string, string | string[]>;

// The condition ticks (Annex A 5b) are stored under details.conditionIssues;
// "none" is None of the above (backend/app/rules.py NO_ISSUES).
export const NO_ISSUES = "none";
export const NO_ISSUES_LABEL = "None of the above";
// The fallback list until /api/config's conditionIssues arrives.
export const CONDITION_ISSUE_FALLBACK = [
  { value: "stains", label: "Stains" },
  { value: "odours", label: "Odours" },
  { value: "moulds", label: "Moulds" },
  { value: "scratches", label: "Scratches" },
  { value: "defects", label: "Defects and damages" },
  { value: "loose_parts", label: "Loose or missing parts" },
  { value: "unusual_noise", label: "Unusual noise" },
  { value: "rust", label: "Rust" },
  { value: "pests", label: "Pest issues (now or in the past: bedbugs, cockroaches, termites)" },
];
export const CONDITION_FOOTNOTE =
  "Let us know to your best knowledge. We hope our beneficiary families will be able to use the " +
  "furniture for long, and do not experience inconvenience or injury as a result of using the " +
  "furniture. Thanks for giving good furniture to our beneficiaries.";

// The old form's bed / sofa stains question (backend/app/rules.py
// CONDITION_RISK_QUESTION), still answered on older listings and clarifications.
export const CONDITION_RISK_QUESTION: Record<string, string> = {
  bed: "stainsMouldBedbugs",
  sofa: "stainsOdoursPests",
};
export const ISSUE_DETAIL_KEYS = ["conditionIssues", "conditionIssueText", "pestTreatment", "pestTreatedOn"];

// What a question can see to decide whether it is asked: the answers so far and
// the item type chosen for its category.
export type QuestionContext = { details: Details; itemType: string };

export type Question = {
  key: string;
  label: string;
  // choice: one answer (a dropdown); multi: tick all that apply (a dropdown of tick boxes).
  kind: "choice" | "multi" | "number" | "text";
  options?: readonly string[];
  unit?: string;
  optional?: boolean;
  min?: number;
  max?: number;
  // For a choice or multi with "Others": the details key of its free text (30 characters).
  otherKey?: string;
  // Number questions only: also offer "Not sure" (stored as the text "Not sure").
  allowNotSure?: boolean;
  // Asked beyond Annex A because the matcher needs it (backend/app/rules.py).
  forMatching?: boolean;
  // Only asked when this returns true.
  showIf?: (context: QuestionContext) => boolean;
};

export type PhotoSlot = {
  key: string;
  label: string;
  optional?: boolean;
  showIf?: (itemType: string) => boolean;
};

export type CategorySpec = {
  // Choices for the item type; "Others" lets the donor type their own.
  itemTypes?: readonly string[];
  // Annex A 2c: brand is required for these, optional for the rest.
  brandRequired?: boolean;
  // Annex A 6. The first slot is the photo shown on cards.
  photoSlots: readonly PhotoSlot[];
  questions: readonly Question[];
};

const YES_NO = ["Yes", "No"] as const;
const WARRANTY = ["Yes", "No", "I am not sure"] as const;
const WORKING = ["Yes", "Yes, with minor issues", "No", "Not sure"] as const;
const ENERGY_TICKS = ["1", "2", "3", "4", "5"] as const;
const CONDITION_PHOTO: PhotoSlot = {
  key: "condition", label: "Condition (defects, scratches, mould etc.)", optional: true,
};
const PLUG_PHOTO: PhotoSlot = { key: "plug", label: "Power plug" };
const BUTTONS_PHOTO: PhotoSlot = { key: "buttons", label: "Button settings" };
const MODEL_LABEL_PHOTO: PhotoSlot = { key: "modelLabel", label: "Model label", optional: true };
// Extra photos, so every category can reach the minimum of 5.
export const ADDITIONAL_PHOTO: PhotoSlot = { key: "additional", label: "Additional photo", optional: true };

const warranty: Question[] = [
  { key: "warranty", label: "Contains warranty?", kind: "choice", options: WARRANTY, optional: true },
  {
    key: "warrantyYears", label: "How many years of warranty left?", kind: "number", unit: "years",
    min: 0, max: 20, optional: true,
    showIf: ({ details }) => details.warranty === "Yes",
  },
];
const energy: Question = {
  key: "energyTicks", label: "Energy efficiency", kind: "choice", options: ENERGY_TICKS, unit: "ticks", optional: true,
};
// Not in Annex A (struck out), kept because the matcher's "working" rule
// reads it (decision 2026-12-06).
const working: Question[] = [
  { key: "working", label: "Is it working normally?", kind: "choice", options: WORKING, forMatching: true },
  {
    key: "issues", label: "If there are issues, please share more", kind: "text", optional: true,
    showIf: ({ details }) => details.working === "Yes, with minor issues" || details.working === "No",
  },
];
const material = (options: readonly string[], optional = false): Question => ({
  key: "material", label: "Material", kind: "multi", options, otherKey: "materialOther", optional,
});

const hasFrame = (type: string) => type === "Bed frame only" || type === "Bed frame and mattress";
const hasMattress = (type: string) => type === "Mattress only" || type === "Bed frame and mattress";
const willDisassemble = ({ details }: QuestionContext) =>
  typeof details.disassembly === "string" && details.disassembly.startsWith("Yes");

export const HALAL_QUESTION: Question = {
  key: "halal",
  label: "Is the item halal?",
  kind: "choice",
  options: ["Halal", "Non-halal", "Not sure"],
};

export const CATEGORY_SPECS: Record<string, CategorySpec> = {
  washing_machine: {
    itemTypes: ["Top Load", "Front Load", "Dryer"],
    brandRequired: true,
    photoSlots: [
      { key: "front", label: "Full front view" },
      { key: "drum", label: "Inside drum" },
      BUTTONS_PHOTO,
      PLUG_PHOTO,
      { key: "hoses", label: "Hoses / connections" },
      MODEL_LABEL_PHOTO,
      CONDITION_PHOTO,
    ],
    questions: [
      { key: "capacityKg", label: "What is the capacity?", kind: "number", unit: "kg", min: 1, max: 30 },
      energy,
      ...warranty,
      ...working,
    ],
  },
  fridge: {
    itemTypes: ["Single Door", "Two-Door", "Three-Door", OTHERS],
    brandRequired: true,
    photoSlots: [
      { key: "front", label: "Full front view" },
      { key: "inside", label: "Inside fridge" },
      { key: "freezer", label: "Freezer compartment" },
      BUTTONS_PHOTO,
      PLUG_PHOTO,
      MODEL_LABEL_PHOTO,
      CONDITION_PHOTO,
    ],
    questions: [
      { key: "capacityLitres", label: "What is the capacity?", kind: "number", unit: "litres", min: 1, max: 1500 },
      energy,
      ...warranty,
      ...working,
    ],
  },
  sofa: {
    itemTypes: ["L-shaped", "Recliner", "Sofa bed", "Ottoman", "Settee", OTHERS],
    photoSlots: [
      { key: "front", label: "Full front view" },
      { key: "side", label: "Side view" },
      { key: "seat", label: "Seating surface" },
      { key: "fabric", label: "Close-up of fabric" },
      { ...PLUG_PHOTO, optional: true },
      CONDITION_PHOTO,
    ],
    questions: [
      material([
        "Cotton", "Linen", "Wool", "Leather", "Rattan", "Polyester", "Velvet",
        "Performance fabric", "Microfibre", OTHERS,
      ]),
      {
        key: "seats", label: "Number of seats", kind: "choice",
        options: ["2-seater", "3-seater", "4-seater", "5-seater", "6-seater"],
      },
    ],
  },
  table: {
    itemTypes: [
      "Dining Table", "Dining Set", "Study Desk", "Coffee Table", "Console Tables", "Side Tables", OTHERS,
    ],
    photoSlots: [
      { key: "front", label: "Full item" },
      { key: "top", label: "Tabletop" },
      { key: "side", label: "Side view" },
      { key: "legs", label: "Legs" },
      CONDITION_PHOTO,
    ],
    questions: [
      material(["Wood", "Marble", "Sintered Stone", "Fabric", "Cane", OTHERS]),
      {
        key: "persons", label: "Good for how many people?", kind: "choice",
        options: [
          "1 person", "2 persons", "4 persons", "6 persons", "8 persons", "10 persons", "More than 10 persons",
        ],
      },
      {
        key: "comesWithChairs", label: "Comes with chairs?", kind: "choice", options: YES_NO,
        showIf: ({ itemType }) => itemType === "Dining Set",
      },
      {
        key: "chairsCount", label: "How many chairs?", kind: "number", min: 1, max: 20,
        showIf: ({ itemType, details }) => itemType === "Dining Set" && details.comesWithChairs === "Yes",
      },
    ],
  },
  chair: {
    itemTypes: [
      "Dining Chair", "Office Chair", "Armchair", "Stool", "Bar Chairs", "Bench", "Lounge Chair", "Ottoman", OTHERS,
    ],
    photoSlots: [
      { key: "front", label: "Full item front view" },
      { key: "side", label: "Side view" },
      { key: "seat", label: "Seat" },
      { key: "backrest", label: "Backrest" },
      { key: "legs", label: "Legs or base" },
      CONDITION_PHOTO,
    ],
    questions: [
      { key: "numberOfChairs", label: "How many chairs?", kind: "number", min: 1, max: 20 },
      material(["Wood", "Fabric", "Leather", "Metal", "Cane", "Glass", "Plastic", OTHERS]),
    ],
  },
  bed: {
    itemTypes: ["Bed frame only", "Mattress only", "Bed frame and mattress"],
    photoSlots: [
      { key: "front", label: "Front view" },
      { key: "side", label: "Side view" },
      { key: "frame", label: "Bed frame", showIf: hasFrame },
      { key: "mattress", label: "Mattress", showIf: hasMattress },
      { key: "mattressSurface", label: "Mattress surface", showIf: hasMattress },
      { key: "headboard", label: "Headboard", optional: true },
      { key: "legs", label: "Legs or base", optional: true },
      { key: "storage", label: "Inside storage", optional: true },
      CONDITION_PHOTO,
    ],
    questions: [
      {
        key: "bedFrameType", label: "Bed frame type", kind: "choice",
        options: ["Storage bed", "Divan", "Pull-out bed", "Double-decker bed", "Loft bed", "Sofa bed"],
        showIf: ({ itemType }) => hasFrame(itemType),
      },
      {
        key: "headboard", label: "Includes headboard?", kind: "choice", options: YES_NO,
        showIf: ({ itemType }) => hasFrame(itemType),
      },
      {
        key: "frameMaterial", label: "Bed frame material", kind: "multi",
        options: ["Wood", "Metal", "Leather", "Plastic", OTHERS], otherKey: "frameMaterialOther", optional: true,
        showIf: ({ itemType }) => hasFrame(itemType),
      },
      { key: "mattressSize", label: "Mattress size", kind: "choice", options: ["Single", "Super Single", "Queen", "King"] },
      {
        key: "mattressMaterial", label: "Mattress material", kind: "choice", optional: true,
        options: ["Memory foam", "Inner spring", "Latex", "I am not sure"],
        showIf: ({ itemType }) => hasMattress(itemType),
      },
      {
        key: "disassembly", label: "Will the bed frame be disassembled upon delivery?", kind: "choice", optional: true,
        options: ["Yes, I will disassemble myself", "No, I need disassembly services", "No"],
        showIf: ({ itemType }) => hasFrame(itemType),
      },
      {
        key: "instructions", label: "Are reassembly instructions available?", kind: "choice", optional: true,
        options: ["Yes", "No", "Not required / straightforward"],
        showIf: (context) => hasFrame(context.itemType) && willDisassemble(context),
      },
      // Not in Annex A, kept because the matcher's base-height rule reads it
      // (the transfer height for a wheelchair user: not the headboard).
      {
        key: "baseHeightCm", label: "Height from the floor to the top of the bed base", kind: "number",
        unit: "cm", min: 1, max: 150, allowNotSure: true, optional: true, forMatching: true,
        showIf: ({ itemType }) => hasFrame(itemType),
      },
      { key: "powerPlug", label: "Power plug?", kind: "choice", options: YES_NO, optional: true },
    ],
  },
  storage: {
    itemTypes: [
      "Wardrobe", "Cupboard", "Cabinet", "Bookshelf", "Chest of Drawers", "Sideboards", "Shelving unit", OTHERS,
    ],
    photoSlots: [
      { key: "front", label: "Front view" },
      { key: "side", label: "Side view" },
      { key: "storage", label: "Inside storage" },
      { key: "doors", label: "Doors / shelves / drawers", optional: true },
      CONDITION_PHOTO,
    ],
    questions: [
      material(["Wood", "Metal", "Glass", "Iron", "Marble", "Stone", "Plastic", OTHERS]),
      {
        key: "disassembly", label: "Will the item be disassembled upon delivery?", kind: "choice", optional: true,
        options: ["Yes, I will disassemble myself", "No"],
      },
      {
        key: "instructions", label: "Are reassembly instructions available?", kind: "choice", optional: true,
        options: ["Yes", "No", "Not required"],
        showIf: willDisassemble,
      },
    ],
  },
  standing_fan: {
    brandRequired: true,
    photoSlots: [
      { key: "front", label: "Front view" },
      { key: "side", label: "Side view" },
      BUTTONS_PHOTO,
      { key: "blades", label: "Blades", optional: true },
      PLUG_PHOTO,
      CONDITION_PHOTO,
    ],
    questions: [...warranty, ...working],
  },
  other: {
    photoSlots: [{ key: "front", label: "Full item" }, CONDITION_PHOTO],
    questions: [],
  },
};

// Annex A 1 "Others": we do not collect these yet.
export const NOT_COLLECTED_ITEMS = [
  "TV",
  "Pots, pans and cutlery",
  "Oven",
  "Air fryer",
  "Clothes",
  "Vacuum cleaner",
  "Baby items (stroller, baby cot etc.)",
  "Gym equipment (e.g. treadmill, bench press)",
];

export function specFor(category: string): CategorySpec {
  return CATEGORY_SPECS[category] ?? CATEGORY_SPECS.other;
}

function shown(question: Question, context: QuestionContext) {
  return !question.showIf || question.showIf(context);
}

// Every question that applies to these answers, for every category the item is
// under (a key asked by two categories is asked once), halal last.
export function questionsFor(
  categories: readonly string[],
  details: Details,
  itemTypes: Record<string, string> = {},
): Question[] {
  const seen = new Set<string>();
  const out: Question[] = [];
  for (const category of categories) {
    const context = { details, itemType: itemTypes[category] ?? "" };
    for (const question of specFor(category).questions) {
      if (seen.has(question.key) || !shown(question, context)) continue;
      seen.add(question.key);
      out.push(question);
    }
  }
  if (categories.length) out.push(HALAL_QUESTION);
  return out;
}

function answered(value: string | string[] | undefined) {
  return Array.isArray(value) ? value.length > 0 : Boolean((value ?? "").trim());
}

// The answers that still apply, so a hidden follow-up is not submitted. The
// "Others" free text goes with its question.
export function applicableDetails(
  categories: readonly string[],
  details: Details,
  itemTypes: Record<string, string> = {},
): Details {
  const keys = new Set<string>();
  for (const question of questionsFor(categories, details, itemTypes)) {
    keys.add(question.key);
    const value = details[question.key];
    if (question.otherKey && (value === OTHERS || (Array.isArray(value) && value.includes(OTHERS))))
      keys.add(question.otherKey);
  }
  return Object.fromEntries(
    Object.entries(details).filter(([key, value]) => keys.has(key) && answered(value)),
  );
}

// The first unanswered required question, or "" when all are answered.
export function missingDetail(
  categories: readonly string[],
  details: Details,
  itemTypes: Record<string, string> = {},
): string {
  for (const question of questionsFor(categories, details, itemTypes)) {
    const value = details[question.key];
    if (!question.optional && !answered(value)) return question.label;
    const hasOther = value === OTHERS || (Array.isArray(value) && value.includes(OTHERS));
    if (question.otherKey && hasOther && !answered(details[question.otherKey]))
      return `${question.label}: please describe "Others"`;
  }
  return "";
}

// The photo slots for every category the item is under (Annex A 6), the main
// category's first, then an "Additional photo" slot. A slot asked by two
// categories is asked once, and is required if either requires it.
export function photoSlotsFor(categories: readonly string[], itemTypes: Record<string, string> = {}): PhotoSlot[] {
  const slots = new Map<string, PhotoSlot>();
  for (const category of categories) {
    for (const slot of specFor(category).photoSlots) {
      if (slot.showIf && !slot.showIf(itemTypes[category] ?? "")) continue;
      const known = slots.get(slot.key);
      slots.set(slot.key, known ? { ...known, optional: known.optional && slot.optional } : slot);
    }
  }
  return [...slots.values(), ADDITIONAL_PHOTO];
}

// Readable fallback for any other key: "someKey" -> "Some key".
function humanise(key: string) {
  const words = key.replace(/([a-z0-9])([A-Z])/g, "$1 $2").toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

// Labels for details keys that are not per-category questions (older listings).
const EXTRA_DETAIL_LABELS: Record<string, string> = {
  needsRepair: "Needs repair before use?",
  included: "What is included?",
  chairsIncluded: "Chairs included",
  assembly: "Assembly",
  materialOther: "Material (other)",
  frameMaterialOther: "Bed frame material (other)",
};

function questionLabel(question: Question) {
  return question.unit ? `${question.label.replace(/\?$/, "")} (${question.unit})` : question.label;
}

// The item's type, brand, model and answers as label/value rows for detail pages.
export function itemFacts(item: {
  category?: string;
  categories?: string[];
  subcategory?: string | null;
  brand?: string | null;
  modelNumber?: string | null;
  details?: Record<string, string | number | boolean | string[]> | null;
}): Array<{ label: string; value: string }> {
  const categories = item.categories?.length ? item.categories : [item.category ?? ""];
  const labels = new Map<string, string>();
  for (const category of categories) {
    for (const question of specFor(category).questions) labels.set(question.key, questionLabel(question));
  }
  labels.set(HALAL_QUESTION.key, HALAL_QUESTION.label);
  for (const [key, label] of Object.entries(EXTRA_DETAIL_LABELS)) {
    if (!labels.has(key)) labels.set(key, label);
  }
  const facts = [
    { label: "Type", value: item.subcategory ?? "" },
    { label: "Brand", value: item.brand ?? "" },
    { label: "Model number", value: item.modelNumber ?? "" },
    // The condition-issue answers are shown as one "Reported: ..." line
    // (common/conditionIssues.tsx ReportedIssue), not as raw rows.
    ...Object.entries(item.details ?? {})
      .filter(([key]) => !ISSUE_DETAIL_KEYS.includes(key))
      .map(([key, value]) => ({
        label: labels.get(key) ?? humanise(key),
        value: typeof value === "boolean" ? (value ? "Yes" : "No") : Array.isArray(value) ? value.join(", ") : String(value),
      })),
  ];
  return facts.filter((fact) => fact.value.trim() !== "");
}
