// "required" excludes a mismatch, "preferred" only ranks and discloses.
export type HouseholdRule = "required" | "preferred" | "not_needed";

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
  };

  delivery?: {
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
      type?: "single" | "double" | "unknown" | null;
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
