// The donor form's state (modules/furniture/FurnitureForm.tsx). Defaults come
// from GET /api/config initialDraft (backend/app/config.py), with
// common/config.ts as the fallback.
export type Draft = {
  // Annex A 1 and 2a: the categories (main one first) and the item type for each.
  categories: string[];
  subcategories: Record<string, string>;
  // The free text when an item type is "Others", per category.
  subcategoryOther: Record<string, string>;
  description: string;
  brand: string;
  modelNumber: string;
  // Answers to the per-category questions (common/donationSpec.ts): text, or a
  // list for a tick-all-that-apply question.
  details: Record<string, string | string[]>;
  condition: string;
  // Annex A 5c: required when any condition issue is ticked.
  conditionNotes: string;
  usageYears: string;
  usageMonths: string;
  quantity: number;
  widthCm: string;
  lengthCm: string;
  depthCm: string;
  heightCm: string;
  neighbourhood: string;
  pickupAddress: string;
  postalCode: string;
  expectedDeliveryDate: string;
  floor: string;
  hasLift: string;
  fitsInLift: string;
  disassembly: string;
  delivery: string;
  deadlineType: "specific" | "flexible";
  collectionDeadline: string;
  availability: string[];
  contactName: string;
  whatsapp: string;
  safeToUse: boolean;
  offeredFree: boolean;
  // "yes" / "no"; "" until answered. Never defaults to "no".
  petHousehold: "" | "yes" | "no";
  smokingHousehold: "" | "yes" | "no";
  // Were the measurements taken exactly or estimated? "" until answered.
  dimensionsApproximate: "" | "exact" | "approximate";
  // When the item can be handed over: now, a later date, or not sure.
  availableFrom: "now" | "date" | "not_sure";
  availableFromDate: string;
  contactConsent: boolean;
  deliveryCostAcknowledged: boolean;
};
