import type { FurnitureView } from "./FurnitureDTO";

// Mirrors backend/app/rules.py. A pairing's verdict is its worst check; the
// score only ranks suggestions that share a verdict.
export type Verdict = "eligible" | "needs_review" | "ineligible";

export type MatchCheck = {
  rule: string;
  verdict: Verdict;
  reason: string;
  // Who has to answer a needs_review question: always "admin" now; the item
  // cannot be requested until the admin has cleared it (rules.ASK_ADMIN).
  ask?: "donor" | "worker" | "admin" | null;
  // True when only the admin's own sign-off clears it (a reported condition).
  signoff?: boolean;
  // Set when this note lowers the item's place in the list.
  rankPenalty?: number;
};

// One ranked item for a case: GET /api/matches/suggestions.
// Nothing is stored until the social worker requests the item.
export type Suggestion = {
  furniture: FurnitureView;
  score: number;
  // Request fit and delivery feasibility; they add up to score.
  fit?: number;
  feasibility?: number;
  fitMax?: number;
  feasibilityMax?: number;
  // Criteria left out for lack of data (e.g. "size" when no space was given).
  notScored?: string[];
  // Points off for missing details on the case or the listing, and which.
  missingDemerit?: number;
  missingFields?: string[];
  // Set when the item is placed lower in the list (see checks for why).
  contestedPenalty?: number;
  rankPenalty?: number;
  // Shown only when the social worker asks for weaker matches.
  weak?: boolean;
  scoreBreakdown: Record<string, number>;
  // Points available per criterion for this item.
  weights?: Record<string, number>;
  reasons: string[];
  // True on the donor's delivery date: the last day for donation.
  urgent?: boolean;
  // Already held for another case: this case can join its waitlist instead.
  waitlist?: boolean;
  // Held, and this case may ask the holder to hand it over.
  swapAvailable?: boolean;
  verdict: Verdict;
  // Every rule that had something to say; eligible ones are notes.
  checks: MatchCheck[];
};

// GET /api/matches/reviews (admin): listings with open admin questions.
export type ReviewQuestion = { rule: string; reason: string; signoff: boolean; sent: boolean };
export type ReviewEntry = { furniture: FurnitureView; questions: ReviewQuestion[] };
