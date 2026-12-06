import { FurniturePhoto } from "./FurniturePhotoDTO";

// Mirrors backend/app/lifecycle.py STATUSES (checked by backend/tests/test_type_sync.py).
export const FURNITURE_STATUSES = [
  "draft",
  "pending_review",
  "available",
  "rejected",
  "matched",
  "to_deliver",
  "in_delivery",
  "delivered",
  "collected",
  "withdrawn",
] as const;

export type FurnitureStatus = (typeof FURNITURE_STATUSES)[number];

export const FURNITURE_STATUS_LABELS: Record<FurnitureStatus, string> = {
  draft: "Draft",
  pending_review: "Needs review",
  available: "Approved",
  rejected: "Rejected",
  matched: "Matched",
  to_deliver: "To deliver",
  in_delivery: "Delivery in progress",
  delivered: "Delivered",
  collected: "Collected",
  withdrawn: "Withdrawn",
};

// What the donor sees. Mirrors backend/app/lifecycle.py DONOR_STAGES.
// Labels only: which stage an item is in, and what can be done, comes from the server.
export const DONOR_STAGES = [
  "drafts",
  "submitted",
  "matched",
  "to_deliver",
  "in_delivery",
  "delivered",
  "cancelled",
] as const;

export type DonorStage = (typeof DONOR_STAGES)[number];

export const STAGE_LABELS: Record<DonorStage, string> = {
  drafts: "Drafts",
  submitted: "Submitted",
  matched: "Matched",
  to_deliver: "To Deliver",
  in_delivery: "Delivery in progress",
  delivered: "Delivery complete",
  cancelled: "Cancelled",
};

// Labels for every condition value: today's five (CONDITION_OPTIONS in
// common/donationSpec.ts) and those on older listings, shown as stored.
// Older values are shown as the level they map to (backend/app/scoring.py
// LEGACY_CONDITIONS).
export const CONDITION_LABELS: Record<string, string> = {
  like_new: "Like new",
  good: "Good condition",
  visible_wear: "Used with visible wear",
  minor_defect: "Minor defect but still usable",
  requires_repair: "Requires repair",
  brand_new: "Like new",
  excellent: "Like new",
  lightly_used: "Good condition",
  well_used: "Used with visible wear",
  usable: "Used with visible wear",
  heavily_used: "Minor defect but still usable",
  repair_needed: "Requires repair",
};

// Everything allowedActions can contain. Mirrors backend/app/lifecycle.py
// CLIENT_ACTIONS (checked by backend/tests/test_type_sync.py).
export const FURNITURE_ACTIONS = [
  "approve",
  "reject",
  "flag_for_review",
  "review_condition",
  "withdraw_listing",
  "cancel_request",
  "accept_match",
  "connect",
  "rematch",
  "cancel_donation",
  "release_match",
  "arrange_delivery",
  "propose_logistics",
  "confirm_logistics",
  "rearrange_logistics",
  "complete_delivery",
  "cancel_delivery",
  "submit",
  "relist",
  "join_waitlist",
  "leave_waitlist",
  "request_swap",
  "accept_swap",
  "decline_swap",
  "edit",
] as const;

export type FurnitureAction = (typeof FURNITURE_ACTIONS)[number];

// The donor arranging transport themselves, rather than one of the priced
// providers (backend/app/lifecycle.py OWN_LOGISTICS).
export const OWN_LOGISTICS = "own";

export function providerLabel(provider: string) {
  return provider === OWN_LOGISTICS ? "Own transport" : provider;
}

// What propose_logistics takes: the State 3 form.
export type LogisticsRequest = {
  provider: string;
  pickupAddress: string;
  deliveryAddress: string;
  deliveryDate: string;
};

export type Furniture = {
  id: string;
  schemaVersion?: number;

  title: string;
  category: string;
  // Every category the item is tagged under, main one first (Annex A 2a).
  categories?: string[];
  subcategory?: string;
  // The item type for each category, for an item under more than one.
  subcategories?: Record<string, string>;
  description?: string;
  // How long it has been used (Annex A 4).
  usage?: { years?: number; months?: number };
  brand?: string;
  modelNumber?: string;
  // Answers to the per-category questions (common/donationSpec.ts).
  // A bed / sofa "Yes" to the stains question adds conditionIssues (a list of
  // backend/app/rules.py CONDITION_ISSUES keys) and conditionIssueText.
  details?: Record<string, string | number | boolean | string[]>;

  condition: string;
  conditionNotes?: string;

  quantity: number;
  status: FurnitureStatus;

  photos?: FurniturePhoto[];

  location?: {
    city?: string;
    district?: string;
  };

  dimensionsCm?: {
    width?: number;
    length?: number;
    height?: number;
    depth?: number;
  };

  collection?: {
    availability?: string[];
    availableUntil?: string | null;
    deadlineType?: string;
    deliveryArea?: string;
    disassembly?: string;
    donorCanDeliver?: boolean;
    fitsInLift?: string;
    floor?: number;
    hasLift?: boolean;
    // "now", "not_sure" or a YYYY-MM-DD date. Absent on older listings.
    availableFrom?: string;
  };

  // Absent on older listings (the question did not exist yet).
  dimensionsApproximate?: boolean | null;

  // Set by the admin on approval (SC-27): does the photo show the listed item
  // type? A mismatch sends the item to Needs review; the category never changes.
  photoCheck?: "matches" | "mismatch";

  // An admin's sign-off on a reported condition issue that needs review
  // (lifecycle.review_condition / approve with conditionAccepted).
  conditionReview?: { issues: string[]; note: string; at: string } | null;

  safety?: {
    donorConfirmedSafe?: boolean;
    offeredFree?: boolean;
    // "yes" / "no". Older listings stored a tick box: true was a yes, false
    // was never an answer (shown as "Not stated").
    petHousehold?: "yes" | "no" | boolean | null;
    smokingHousehold?: "yes" | "no" | boolean | null;
  };

  donorId: string;

  createdAt: string;
  updatedAt?: string;
};

// What every /api/furniture endpoint returns (backend/app/lifecycle.py view()).
// The owner-only fields are present only for the owning donor and admins.
export type FurnitureView = Furniture & {
  donorStage: DonorStage;
  allowedActions: FurnitureAction[];
  submittedAt?: string;

  // The waitlist (backend/app/lifecycle.py): everyone sees its length, a
  // waiting social worker their place, the parties who is waiting.
  // Set once the social worker has passed on a thank-you note (backend/app/thanks.py).
  thankYouSentAt?: string;
  waitlistLength?: number;
  waitlistPosition?: number;
  waitlist?: Array<{ organisation?: string; requestedAt?: string }>;
  // GET /api/matches/waitlist only: the caller's cases in the queue.
  waitlistCaseIds?: string[];
  // A more urgent case asked the holder to hand the item over (holder and admins).
  swapRequest?: SwapRequest | null;
  // The caller has an open swap request on this item.
  swapRequestedByMe?: boolean;

  // Questions social workers asked the donor (SC-19, lifecycle.clarification_request).
  // Parties only. Answering edits details[field]; the server then sets answeredAt.
  clarifications?: Clarification[];

  // The reported condition issues still waiting for an admin's
  // sign-off (rules.condition_review_issues); empty once signed off.
  conditionToReview?: string[];

  expectedDeliveryDate?: string;
  cancelReason?: string | null;
  cancelKind?: CancelKind;
  deliveryCostAcknowledged?: boolean;
  relistedAt?: string;
  statusChangedAt?: string;
  matchSummary?: MatchSummary;
  private?: {
    pickupAddress?: string;
    postalCode?: string;
    // The beneficiary's address, kept only while a delivery is being arranged.
    deliveryAddress?: string | null;
  };
};

export type SwapRequest = {
  caseId?: string;
  organisation?: string;
  priority?: string;
  requestedAt?: string;
};

// GET /api/matches/ended: matches of the caller's that ended recently.
export type EndedMatch = {
  caseId?: string;
  kind: string;
  by: "donor" | "social_worker" | "admin" | "system";
  reason?: string | null;
  at: string;
};

export type EndedMatchEntry = {
  furniture: Pick<FurnitureView, "id" | "title" | "category" | "photos" | "status">;
  ended: EndedMatch[];
};

export type Clarification = {
  rule: string;
  question: string;
  // The details key that answers it, or null when it is answered another way
  // (e.g. new measurements or a new photo, through the edit page).
  field: string | null;
  // Choices to pick from, or null for a number in cm.
  options: string[] | null;
  caseId?: string;
  askedAt: string;
  answeredAt: string | null;
};

// Why a cancelled donation was cancelled (backend/app/lifecycle.py cancel_kind()).
export type CancelKind = "donor" | "rejected" | "removed" | "no_match" | "no_connect" | "deadline_passed";

// The active match, as the donor, the matched social worker or an admin sees it.
export type MatchSummary = {
  organisation?: string;
  matchedAt?: string;
  connectBy?: string;
  connectedAt?: string | null;
  connected: boolean;
  overdue: boolean;
  // Donor and admins only: the social worker's WhatsApp number.
  whatsapp?: string;
  // Social worker and admins only.
  caseId?: string;
  // The delivery details the donor sent; absent until they do (State 3).
  logistics?: {
    provider: string;
    deliveryDate: string;
    proposedAt?: string;
    confirmedAt?: string;
  };
};

// GET /api/furniture/mine
export type MyFurnitureResponse = {
  items: FurnitureView[];
  counts: Record<DonorStage, number>;
};
