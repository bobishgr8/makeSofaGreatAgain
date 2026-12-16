// The social worker request form (PRD EPIC 5a): which questions apply to which
// item type (Annex B), the answers (Annex A) and the sizing presets (Annex C).
// Mirrors backend/app/case_spec.py; backend/tests/test_case_form.py checks
// that SUBTYPES matches, so keep its one-pair-per-line format.

export type Option = [string, string];

// Keys are the donor form's item types as the matcher slugs them.
export const SUBTYPES: Record<string, Option[]> = {
  washing_machine: [
    ["top_load", "Top-load washing machine"],
    ["front_load", "Front-load washing machine"],
    ["dryer", "Dryer"],
  ],
  fridge: [
    ["single_door", "Single door"],
    ["two_door", "Two door"],
    ["three_door", "Three door"],
    ["others", "Others"],
  ],
  sofa: [
    ["l_shaped", "L-shaped"],
    ["recliner", "Recliner"],
    ["sofa_bed", "Sofa bed"],
    ["ottoman", "Ottoman"],
    ["settee", "Settee"],
    ["others", "Others"],
  ],
  table: [
    ["dining_table", "Dining table"],
    ["dining_set", "Dining set (table and chairs)"],
    ["study_desk", "Study desk"],
    ["coffee_table", "Coffee table"],
    ["console_tables", "Console table"],
    ["side_tables", "Side table"],
    ["others", "Others"],
  ],
  chair: [
    ["dining_chair", "Dining chair"],
    ["office_chair", "Office chair"],
    ["armchair", "Armchair"],
    ["stool", "Stool"],
    ["bar_chairs", "Bar chair"],
    ["bench", "Bench"],
    ["lounge_chair", "Lounge chair"],
    ["ottoman", "Ottoman"],
    ["others", "Others"],
  ],
  bed: [
    ["bed_frame_only", "Bed frame only"],
    ["mattress_only", "Mattress only"],
    ["bed_frame_and_mattress", "Bed frame and mattress"],
  ],
  storage: [
    ["wardrobe", "Wardrobe"],
    ["cupboard", "Cupboard"],
    ["cabinet", "Cabinet"],
    ["bookshelf", "Bookshelf"],
    ["chest_of_drawers", "Chest of drawers"],
    ["sideboards", "Sideboard"],
    ["shelving_unit", "Shelving unit"],
    ["others", "Others"],
  ],
  standing_fan: [
    ["standing_fan", "Standing fan"],
  ],
};

// Types on cases made with the earlier form, for showing them.
const LEGACY_LABELS: Record<string, string> = {
  either: "Any type",
  washer: "Washing machine (any)",
  washer_dryer: "Washer-dryer",
};

export function subtypeLabel(category: string, key?: string | null) {
  if (!key) return null;
  return SUBTYPES[category]?.find(([value]) => value === key)?.[1] ?? LEGACY_LABELS[key] ?? key.replace(/_/g, " ");
}

export const OTHERS = "others";
export const SUBTYPE_OTHER_MAX = 50;
export const REASON_MAX = 200;
export const OTHER_REQUIREMENT_MAX = 100;

// Annex B: the extra question IDs per category and type ("*" = every type).
const EXTRA_QUESTIONS: Record<string, Record<string, string[]>> = {
  washing_machine: {
    top_load: ["L01", "L02", "L03", "L04"],
    front_load: ["L01", "L02", "L03", "L04"],
    dryer: ["L02", "L03", "L05"],
  },
  fridge: { two_door: ["F01", "F02", "F03", "L03"], "*": ["F01", "F03", "L03"] },
  sofa: { sofa_bed: ["S01", "S04", "Q06"], ottoman: ["Q06"], "*": ["S01", "Q06"] },
  table: { dining_table: ["S01", "T01", "T02"], dining_set: ["S01", "T01", "T02"], study_desk: ["T02", "S01"], "*": [] },
  chair: {
    dining_chair: ["H01", "Q06"],
    office_chair: ["H01", "Q06"],
    stool: ["H01", "Q06"],
    bar_chairs: ["H01", "Q06"],
    bench: ["S01", "Q06"],
    "*": ["Q06"],
  },
  bed: {
    bed_frame_only: ["B01", "B02", "B03", "S04", "Q06"],
    mattress_only: ["B01", "B02", "S04", "Q06"],
    bed_frame_and_mattress: ["B01", "B03", "S04", "Q06"],
  },
  storage: { "*": ["ST01", "ST02"] },
  standing_fan: { "*": [] },
};

export const isSized = (category: string) => category !== "standing_fan";

export function questionsFor(category: string, subtype: string): Set<string> {
  const table = EXTRA_QUESTIONS[category] ?? {};
  const ids = table[subtype] ?? table["*"] ?? [];
  return new Set(isSized(category) ? [...ids, "Z01", "Z02"] : ids);
}

const YES_NO_UNSURE: Option[] = [
  ["yes", "Yes"],
  ["no", "No"],
  ["not_sure", "Not sure"],
];
export { YES_NO_UNSURE };

export const LAUNDRY_USERS: Option[] = [
  ["1-2", "1–2 people"],
  ["3-4", "3–4 people"],
  ["5-6", "5–6 people"],
  ["7-8", "7–8 people"],
  ["9-10", "9–10 people"],
  ["10+", "More than 10"],
  ["not_sure", "Not sure"],
];
export const DRYER_TYPES: Option[] = [
  ["vented", "Vented"],
  ["condenser", "Condenser"],
  ["heat_pump", "Heat pump"],
  ["any", "Any"],
  ["not_sure", "Not sure"],
];
export const TWO_DOOR_STYLES: Option[] = [
  ["top_bottom", "Top and bottom"],
  ["side_by_side", "Side by side"],
  ["either", "Either"],
  ["not_sure", "Not sure"],
];
export const FOOD_USE: Option[] = [
  ["no_preference", "No preference"],
  ["halal_only", "Only used for halal food"],
  ["not_sure", "Not sure"],
];
export const TABLE_SHAPES: Option[] = [
  ["round", "Round"],
  ["square", "Square"],
  ["rectangular", "Rectangular"],
  ["oval", "Oval"],
  ["no_preference", "No preference"],
];
export const DESK_USES: Option[] = [
  ["writing", "Writing and homework"],
  ["laptop", "Laptop"],
  ["desktop", "Desktop computer"],
  ["mixed", "A mix"],
];
export const BED_SIZES: Option[] = [
  ["single", "Single (91 × 190 cm)"],
  ["super_single", "Super single (107 × 190 cm)"],
  ["queen", "Queen (152 × 190 cm)"],
  ["king", "King (183 × 190 cm)"],
  ["custom", "Custom size"],
  ["not_sure", "Not sure"],
];
export const FRAME_DESIGNS: Option[] = [
  ["standard", "Standard frame"],
  ["storage", "With storage"],
  ["divan", "Divan"],
  ["pull_out", "Pull-out (trundle)"],
  ["bunk", "Bunk bed"],
  ["loft", "Loft bed"],
  ["no_preference", "No preference"],
];
export const OPENINGS: Option[] = [
  ["hinged", "Hinged doors"],
  ["sliding", "Sliding doors"],
  ["drawers", "Drawers"],
  ["open", "Open shelves"],
  ["any", "Any"],
];
export const SPACE_BASIS: Option[] = [
  ["net", "Just the item (net)"],
  ["gross", "The whole gap, wall to wall (gross)"],
  ["not_sure", "Not sure"],
];
export const ACCESS: Option[] = [
  ["level_1", "Ground floor (level 1)"],
  ["lift", "There is a lift to the floor"],
  ["no_lift", "No lift: stairs only"],
  ["not_sure", "Not sure"],
];
export const DIFFICULTIES: Option[] = [
  ["stairs", "Stairs"],
  ["narrow_corridor", "Narrow corridor"],
  ["narrow_entrance", "Narrow entrance"],
  ["not_sure", "Not sure"],
  ["none", "None"],
];
export const DOOR_TYPES: Option[] = [
  ["single", "Single door (standard HDB)"],
  ["double", "Double door"],
  ["others", "Something else (measure the opening)"],
  ["unknown", "Not sure"],
];
export const HOUSEHOLD_RULES: Option[] = [
  ["not_needed", "Not needed"],
  ["preferred", "Preferred (rank higher, don't exclude)"],
  ["required", "Required"],
  ["not_sure", "Not sure"],
];

// Washer guidance (Annex A): people using it -> suggested kg.
const WASHER_KG_BY_USERS: Record<string, [number, number]> = {
  "1-2": [6, 7],
  "3-4": [8, 9],
  "5-6": [9, 10],
  "7-8": [10, 12],
  "9-10": [12, 16],
};
export function suggestedKg(users: string, highVolume: string): [number, number] | null {
  const band = WASHER_KG_BY_USERS[users];
  if (!band) return null;
  const extra = highVolume === "yes" ? 2 : 0;
  return [band[0] + extra, band[1] + extra];
}

export type Size = { width: number; depth: number; height: number };

// Annex C: washer presets by kg.
const WASHER_PRESETS: Array<[[number, number], Size]> = [
  [[6, 7], { width: 60, depth: 48, height: 85 }],
  [[8, 10], { width: 60, depth: 65, height: 85 }],
  [[11, 12], { width: 60, depth: 65, height: 85 }],
  [[13, 99], { width: 68.6, depth: 85, height: 99 }],
];
export function washerPreset(kg: number): Size | null {
  return WASHER_PRESETS.find(([[low, high]]) => kg >= low && kg <= high)?.[1] ?? null;
}

// Annex C: fridge configurations (min, max).
export const FRIDGE_PRESETS: Record<string, { label: string; litres: [number, number]; width: [number, number]; depth: [number, number]; height: [number, number] }> = {
  single_door: { label: "Single door", litres: [100, 250], width: [50, 60], depth: [55, 65], height: [100, 160] },
  top_bottom: { label: "Two door, top and bottom", litres: [220, 450], width: [55, 75], depth: [60, 75], height: [150, 185] },
  side_by_side: { label: "Two door, side by side", litres: [500, 650], width: [85, 92], depth: [65, 75], height: [175, 185] },
  three_door: { label: "Three door", litres: [300, 450], width: [60, 70], depth: [65, 75], height: [170, 185] },
};

// Annex C: mattress sizes (width x length).
export const MATTRESS_CM: Record<string, [number, number]> = {
  single: [91, 190],
  super_single: [107, 190],
  queen: [152, 190],
  king: [183, 190],
};

// A rough guide for types Annex C has no preset for (W x D x H cm): shown as
// "a typical one", never used for matching.
export const TYPICAL_CM: Record<string, Size> = {
  "sofa:l_shaped": { width: 250, depth: 160, height: 85 },
  "sofa:recliner": { width: 90, depth: 95, height: 100 },
  "sofa:sofa_bed": { width: 190, depth: 90, height: 85 },
  "sofa:ottoman": { width: 60, depth: 60, height: 45 },
  "sofa:*": { width: 180, depth: 85, height: 85 },
  "table:dining_table": { width: 150, depth: 90, height: 75 },
  "table:dining_set": { width: 150, depth: 90, height: 75 },
  "table:study_desk": { width: 120, depth: 60, height: 75 },
  "table:coffee_table": { width: 100, depth: 55, height: 45 },
  "table:console_tables": { width: 110, depth: 35, height: 80 },
  "table:side_tables": { width: 50, depth: 50, height: 55 },
  "table:*": { width: 120, depth: 70, height: 75 },
  "chair:bench": { width: 120, depth: 40, height: 45 },
  "chair:armchair": { width: 80, depth: 85, height: 90 },
  "chair:lounge_chair": { width: 80, depth: 90, height: 90 },
  "chair:*": { width: 50, depth: 55, height: 90 },
  "storage:wardrobe": { width: 100, depth: 60, height: 200 },
  "storage:cupboard": { width: 80, depth: 45, height: 180 },
  "storage:cabinet": { width: 80, depth: 40, height: 90 },
  "storage:bookshelf": { width: 80, depth: 30, height: 180 },
  "storage:chest_of_drawers": { width: 80, depth: 45, height: 100 },
  "storage:sideboards": { width: 150, depth: 45, height: 80 },
  "storage:shelving_unit": { width: 80, depth: 35, height: 180 },
  "storage:*": { width: 90, depth: 45, height: 150 },
  "fridge:*": { width: 60, depth: 65, height: 170 },
  "washing_machine:*": { width: 60, depth: 65, height: 85 },
};

// Washer allowances for a gross measurement (Annex C), deducted once.
export const WASHER_ALLOWANCE = { side: 2.5, rear: 15, aboveTopLoad: 50, front: 50 };

// Gross -> net, as backend/app/case_spec.net_space does.
export function netSpace(category: string, subtype: string, entered: Partial<Size>, basis: string): Partial<Size> {
  if (basis !== "gross" || category !== "washing_machine") return entered;
  const out: Partial<Size> = { ...entered };
  if (out.width !== undefined) out.width = round1(out.width - 2 * WASHER_ALLOWANCE.side);
  if (out.depth !== undefined) out.depth = round1(out.depth - WASHER_ALLOWANCE.rear);
  if (out.height !== undefined && subtype === "top_load") out.height = round1(out.height - WASHER_ALLOWANCE.aboveTopLoad);
  return out;
}

function round1(value: number) {
  return Math.round(value * 10) / 10;
}

export const TALL_STORAGE = ["wardrobe", "cupboard", "bookshelf", "shelving_unit", "others"];
export const STORAGE_OPENING: Record<string, string> = {
  chest_of_drawers: "drawers",
  bookshelf: "open",
  shelving_unit: "open",
};
// Room usually needed in front to open or use it (cm).
export const OPENING_ROOM_CM: Record<string, number> = { washing_machine: 50, fridge: 60, storage: 50 };
// Room to pull a dining chair out (cm).
export const CHAIR_PULL_OUT_CM = 60;
