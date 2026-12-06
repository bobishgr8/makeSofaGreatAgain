import { useState } from "react";

import Button from "../../../common/components/Button";
import FormField from "../../../common/components/FormField";
import StatusBadge from "../../../common/components/StatusBadge";
import { api } from "../../../common/api";
import { addDays, formatDate, todaySgt } from "../../../common/dates";
import { MIN_COLLECTION_DAYS } from "../../../common/donationSpec";
import type { CancelKind, FurnitureView } from "../../../common/dto/FurnitureDTO";
import { primaryPhoto, type StageViewProps } from "../useDonorFurniture";
import { DetailsCard } from "./SubmittedView";

const CANCELLED_MESSAGES: Record<CancelKind, string> = {
  donor: "You cancelled this donation.",
  rejected: "Not accepted after review.",
  removed: "Our team took this listing down.",
  no_match: "We couldn't find a match before your expected delivery date.",
  no_connect: "This match closed because we didn't hear from you within 5 days.",
  deadline_passed: "The deliver-by date passed before the item was delivered, so we cancelled the donation.",
};

export default function CancelledView({ item, onChange }: StageViewProps) {
  const photo = primaryPhoto(item);
  const kind = item.cancelKind ?? "donor";
  // The system's reasons are codes, not something a person wrote.
  const showReason =
    item.cancelReason && (kind === "donor" || kind === "rejected" || kind === "removed");

  return (
    <>
      <div className="donor-item-summary">
        {photo ? (
          <img className="donor-item-photo" src={photo.url} alt={item.title} />
        ) : (
          <div className="donor-item-photo" />
        )}
        <div className="donor-item-status">
          <StatusBadge stage="cancelled" />
          {item.statusChangedAt && <small>Cancelled on {formatDate(item.statusChangedAt)}</small>}
        </div>
      </div>

      <div className="info-card">
        <div>
          <strong>{CANCELLED_MESSAGES[kind]}</strong>
          {showReason && <p>Reason: {item.cancelReason}</p>}
        </div>
      </div>

      {item.allowedActions.includes("relist") && <RelistCard item={item} onChange={onChange} />}

      <DetailsCard item={item} />
    </>
  );
}

// PRD EPIC 2: list a cancelled donation again, with a new deliver-by date.
function RelistCard({ item, onChange }: { item: FurnitureView; onChange: (item: FurnitureView) => void }) {
  const earliest = addDays(todaySgt(), MIN_COLLECTION_DAYS);
  const [date, setDate] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function relist() {
    if (!date || date < earliest) return setError(`Choose a date at least ${MIN_COLLECTION_DAYS} days from today.`);
    setBusy(true);
    setError("");
    try {
      onChange(
        await api<FurnitureView>(`/api/furniture/${item.id}/actions/relist`, {
          method: "POST",
          body: JSON.stringify({ expected_status: item.status, expectedDeliveryDate: date }),
        }),
      );
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "We could not relist this donation.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="relist-card">
      <h2>Still have the item?</h2>
      <p>List it again with a new deliver-by date. It will be checked by our team before it is shown.</p>
      <FormField label="New deliver-by date">
        <input type="date" min={earliest} value={date} onChange={(event) => setDate(event.target.value)} />
      </FormField>
      {error && <p className="error">{error}</p>}
      <Button type="button" onClick={relist} disabled={busy}>
        {busy ? "Relisting…" : "Relist with new date"}
      </Button>
    </section>
  );
}
