export type Draft = {
  title: string;
  category: string;
  subcategory: string;
  brand: string;
  modelNumber: string;
  // Answers to the per-category questions (common/donationSpec.ts).
  details: Record<string, string>;
  condition: string;
  conditionNotes: string;
  quantity: number;
  widthCm: string;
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
  // "Does it need any repair before use?" (sent as details.needsRepair). "" until answered.
  needsRepair: "" | "yes" | "no";
  smokingHousehold: "" | "yes" | "no";
  // Were the measurements taken exactly or estimated? "" until answered.
  dimensionsApproximate: "" | "exact" | "approximate";
  // When the item can be handed over: now, a later date, or not sure.
  availableFrom: "now" | "date" | "not_sure";
  availableFromDate: string;
  contactConsent: boolean;
  deliveryCostAcknowledged: boolean;
};
