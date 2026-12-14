// A listing card (PRD EPIC 10b): the item header from Table 1 (cut at 30
// characters), "item type, area", the dimensions with (W)/(L)/(D)/(H), the
// condition, and delivery and quantity in the meta row. With `to`, the card links there.

import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { ReportedIssue } from "../../common/conditionIssues";
import Card from "../../common/components/Card";
import { CONDITION_LABELS, type Furniture } from "../../common/dto/FurnitureDTO";
import { dimensionsText, itemHeader } from "../../common/furnitureHeader";

export const CARD_NAME_MAX = 30;

function cut(text: string, max: number) {
  return text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text;
}

export function primaryPhotoOf(item: Furniture) {
  return item.photos?.find((photo) => photo.isPrimary) ?? item.photos?.[0];
}

export default function FurnitureCard({
  item,
  onClick,
  to,
  footer,
}: {
  item: Furniture;
  onClick?: (item: Furniture) => void;
  to?: string;
  // Shown under the meta row, outside the link (e.g. an "I want this" button).
  footer?: ReactNode;
}) {
  const photo = primaryPhotoOf(item);
  const name = item.title || itemHeader(item);
  const subHeader = [item.subcategory || null, item.location?.district || "Singapore"].filter(Boolean).join(", ");
  const dimensions = dimensionsText(item.dimensionsCm);
  const condition = CONDITION_LABELS[item.condition] ?? item.condition;

  const body = (
    <>
      {photo && <img src={photo.url} alt={name} className="furniture-card-image" />}

      <div className="furniture-card-content">
        <div className="furniture-card-heading">
          <h2 title={name.length > CARD_NAME_MAX ? name : undefined}>{cut(name, CARD_NAME_MAX)}</h2>
          {condition && <span className="pill">{condition}</span>}
        </div>

        <p>{subHeader}</p>

        <ReportedIssue item={item} />

        {dimensions && <small>{dimensions}</small>}

        <div className="furniture-card-meta">
          {item.collection?.donorCanDeliver ? "Donor can deliver" : "Collection only"} · Quantity: {item.quantity ?? 1}
        </div>
      </div>
    </>
  );

  return (
    <Card className="furniture-card">
      {to ? (
        <Link to={to} className="furniture-card-link">
          {body}
        </Link>
      ) : (
        <div
          onClick={onClick ? () => onClick(item) : undefined}
          style={onClick ? { cursor: "pointer" } : undefined}
        >
          {body}
        </div>
      )}
      {footer && <div className="furniture-card-footer">{footer}</div>}
    </Card>
  );
}
