import { Link, useNavigate } from "react-router-dom";

import Button from "../../../common/components/Button";
import StatusBadge from "../../../common/components/StatusBadge";
import { formatDate } from "../../../common/dates";
import type { FurnitureView } from "../../../common/dto/FurnitureDTO";
import { AnnexDetailsTable } from "../../furniture/FurniturePreviewModal";
import ClarificationsCard from "../ClarificationsCard";
import { primaryPhoto, type StageViewProps } from "../useDonorFurniture";

// State 1: the donation is in (pending review or approved); no match yet.
export default function SubmittedView({ item, onChange }: StageViewProps) {
  const navigate = useNavigate();
  const photo = primaryPhoto(item);

  return (
    <>
      <div className="donor-item-summary">
        {photo ? (
          <img className="donor-item-photo" src={photo.url} alt={item.title} />
        ) : (
          <div className="donor-item-photo" />
        )}
        <div className="donor-item-status">
          <StatusBadge stage="submitted" listed={item.status === "available"} />
          {item.submittedAt && <small>Submitted on {formatDate(item.submittedAt)}</small>}
        </div>
      </div>

      <div className="info-card">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
          <circle cx="11" cy="11" r="7" />
          <path d="m20 20-3.5-3.5" />
        </svg>
        <div>
          <strong>Match details</strong>
          <p>We are looking for a match. Stay tuned!</p>
        </div>
      </div>

      <ClarificationsCard item={item} onChange={onChange} />

      {item.allowedActions.includes("cancel_request") && (
        <Button
          type="button"
          className="secondary block"
          onClick={() => navigate(`/donor/furniture/${item.id}/cancel?action=cancel_request`)}
        >
          Cancel request
        </Button>
      )}

      <DetailsCard item={item} />
    </>
  );
}

export function DetailsCard({ item }: { item: FurnitureView }) {
  return (
    <section className="donor-item-details">
      <header>
        <h2>Details</h2>
        {item.allowedActions.includes("edit") && (
          <Link to={`/donor/furniture/${item.id}/edit`}>Edit</Link>
        )}
      </header>
      {/* PRD EPIC 1 Annex B: every row, a dash where nothing was given. */}
      <AnnexDetailsTable item={item} />
      {item.waitlist && item.waitlist.length > 0 && (
        <DetailRow
          label="Waiting"
          value={`${item.waitlist.length} more social worker${item.waitlist.length === 1 ? "" : "s"} would like it`}
        />
      )}
    </section>
  );
}

export function DetailRow({ label, value }: { label: string; value?: string | null }) {
  return (
    <div className="detail-row">
      <span>{label}</span>
      <strong>{value || "Not provided"}</strong>
    </div>
  );
}
