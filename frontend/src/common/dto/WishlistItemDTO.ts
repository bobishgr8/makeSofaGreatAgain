// Mirrors backend/app/cases.py's public_wishlist() output: one entry per
// need on an open case, deliberately stripped of case id / social worker id
// and anything more identifying than household.summary already is.
export type WishlistItem = {
  category: string;
  // The type asked for (CaseForm SUBTYPES key); null when any type will do.
  subtype?: string | null;
  neighbourhood?: string;
  summary?: string;
  priority: "standard" | "high" | "urgent";
  // The deliver-by date (YYYY-MM-DD), and whether it is 7 days or less away (PRD EPIC 10c).
  neededBy?: string | null;
  urgent?: boolean;
};
