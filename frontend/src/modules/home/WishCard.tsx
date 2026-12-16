// One wishlist card (PRD EPIC 10c): the item, where it's needed, an "Urgent"
// label when it's needed in 7 days or less, and "View request" for the
// household's summary and a way to start donating (/donate asks guests to log in).

import { useState } from "react";
import { Link } from "react-router-dom";

import Card from "../../common/components/Card";
import { formatDate } from "../../common/dates";
import type { WishlistItem } from "../../common/dto/WishlistItemDTO";
import { subtypeLabel } from "../../common/caseSpec";

export function wishName(item: WishlistItem, categoryLabels: Record<string, string>): string {
  const type = item.subtype && item.subtype !== "either" && item.subtype !== item.category ? subtypeLabel(item.category, item.subtype) : null;
  const name = type ?? categoryLabels[item.category] ?? item.category;
  return name.charAt(0).toUpperCase() + name.slice(1);
}

export default function WishCard({
  item,
  categoryLabels,
}: {
  item: WishlistItem;
  categoryLabels: Record<string, string>;
}) {
  const [open, setOpen] = useState(false);

  return (
    <Card className="landing-listing-card">
      <div className="landing-listing-photo" />

      <div className="landing-listing-heading">
        <h3>{wishName(item, categoryLabels)}</h3>
        {item.urgent && <span className="pill pill-danger">Urgent</span>}
      </div>

      <p className="landing-listing-condition">
        {item.neighbourhood ? `Needed in ${item.neighbourhood}` : "Needed in Singapore"}
      </p>

      {open && (
        <div className="wish-request">
          {item.summary && <p>{item.summary}</p>}
          <p className="muted-text">
            {item.neededBy ? `Needed by ${formatDate(item.neededBy)}` : "No fixed date"}
          </p>
          <Link className="button" to="/donate">
            I want to donate
          </Link>
        </div>
      )}

      <div className="landing-listing-meta">
        <button type="button" className="link-button" aria-expanded={open} onClick={() => setOpen((shown) => !shown)}>
          {open ? "Hide request" : "View request"}
        </button>
      </div>
    </Card>
  );
}
