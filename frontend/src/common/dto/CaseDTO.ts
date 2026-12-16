// "required" excludes a mismatch, "preferred" only ranks and discloses.
export type HouseholdRule = "required" | "preferred" | "not_needed" | "not_sure";
type Range = { min?: number | null; max?: number | null } | null;
type YesNoUnsure = "yes" | "no" | "not_sure" | null;

// Mirrors backend/app/cases.py clean_need. A field that is missing marks a case
// made before the question existed; null means "not given", never "no".
export type CaseNeed = {
  category?: string;
  // The space the item has to fit in. Items that are too big are Not eligible.
  maxDimensionsCm?: {
    width?: number;
    depth?: number;
    height?: number;
  };
  subtype?: string;
  halalRequired?: boolean;
  mustWork?: boolean;
  // Part -> how many: { frame: 1, mattress: 1 } or { chairs: 4 }.
  components?: Record<string, number>;
  partialAcceptable?: "yes" | "no" | null;
  baseHeightCm?: number | null;
  // PRD EPIC 5a request form (backend/app/case_spec.py, Annex A).
  subtypeOther?: string | null;
  alternatives?: string[];
  quantity?: number;
  spaceMeasured?: boolean;
  spaceBasis?: "gross" | "net" | "not_sure" | null;
  spaceEnteredCm?: { width?: number; depth?: number; height?: number };
  roomToOpen?: YesNoUnsure;
  roomToOpenCm?: number | null;
  foodUse?: "no_preference" | "halal_only" | "not_sure" | null;
  laundryUsers?: string | null;
  highVolume?: YesNoUnsure;
  loadKg?: Range;
  powerSocket?: YesNoUnsure;
  waterInlet?: YesNoUnsure;
  drainage?: YesNoUnsure;
  dryerType?: string | null;
  dryerVentReady?: YesNoUnsure;
  litres?: Range;
  twoDoorStyle?: string | null;
  seatsMin?: number | null;
  sleepers?: number | null;
  tableShape?: string | null;
  deskUse?: string | null;
  chairsNeeded?: number | null;
  surfaceHeightCm?: number | null;
  bedSize?: string | null;
  bedSizeCm?: { width?: number; length?: number } | null;
  existingSizeCm?: { width?: number; length?: number } | null;
  frameDesign?: string | null;
  opening?: string | null;
  wallAnchor?: YesNoUnsure;
  otherRequirement?: string | null;
};

// Mirrors backend/app/cases.py's stored case document shape.
export type Case = {
  id: string;
  reference?: string;

  household?: {
    summary?: string;
    petFree?: HouseholdRule | null;
    smokeFree?: HouseholdRule | null;
  };

  location?: {
    city?: string;
    district?: string;
    postalCode?: string;
  };

  delivery?: {
    access?: "level_1" | "lift" | "no_lift" | "not_sure" | null;
    difficulties?: string[] | null;
    // Private: only the case's social worker and admins can read it.
    address?: { block?: string | null; street?: string | null; unit?: string | null; postalCode?: string | null } | null;
    hasLift?: boolean | "not_sure" | null;
    transportAvailable?: boolean;
    deliverBy?: string | null;
    floor?: number | null;
    stairsFlights?: number | null;
    liftDoorWidthCm?: number | null;
    liftDepthCm?: number | null;
    narrowEntrance?: boolean;
    entranceWidthCm?: number | null;
    entranceHeightCm?: number | null;
    // The front door (backend/app/cases.py clean_door). Blank fields mean
    // the standard HDB single-leaf door is assumed.
    door?: {
      type?: "single" | "double" | "unknown" | "others" | null;
      clearWidthCm?: number | null;
      clearHeightCm?: number | null;
      doubleLeafOpens?: boolean | null;
      gateWidthCm?: number | null;
      doorHeightCm?: number | null;
      stepHeightCm?: number | null;
      corridorCeilingCm?: number | null;
    };
  };

  priority?: "standard" | "high" | "urgent";
  status?: string;
  needs?: CaseNeed[];
  // Which furniture is matched to which need, by category. Written by the server only.
  fulfilment?: Record<string, string>;
  // The same, for needs whose furniture has been delivered.
  delivered?: Record<string, string>;

  socialWorkerId?: string;
  createdAt?: string;
  updatedAt?: string;
};
