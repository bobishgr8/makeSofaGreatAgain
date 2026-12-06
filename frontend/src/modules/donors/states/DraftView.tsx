import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import Button from "../../../common/components/Button";
import StatusBadge from "../../../common/components/StatusBadge";
import { api } from "../../../common/api";
import { formatDate } from "../../../common/dates";
import { primaryPhoto, type StageViewProps } from "../useDonorFurniture";
import { DetailsCard } from "./SubmittedView";

// PRD EPIC 2 "Drafts": saved but not submitted. The donor continues it in the
// form, or deletes it.
export default function DraftView({ item }: StageViewProps) {
  const navigate = useNavigate();
  const photo = primaryPhoto(item);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState("");

  async function remove() {
    try {
      await api(`/api/furniture/${item.id}`, { method: "DELETE" });
      navigate("/donor", { replace: true });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "We could not delete this draft.");
    }
  }

  return (
    <>
      <div className="donor-item-summary">
        {photo ? <img className="donor-item-photo" src={photo.url} alt={item.title} /> : <div className="donor-item-photo" />}
        <div className="donor-item-status">
          <StatusBadge stage="drafts" />
          {item.updatedAt && <small>Last saved {formatDate(item.updatedAt)}</small>}
        </div>
      </div>

      <div className="info-card">
        <div>
          <strong>Not submitted yet</strong>
          <p>Finish the remaining questions and submit, so we can start looking for a match.</p>
        </div>
      </div>

      <Link className="button block" to={`/donate?draft=${item.id}`}>
        Continue editing
      </Link>
      {confirming ? (
        <div className="confirm-row">
          <span>Delete this draft? This cannot be undone.</span>
          <Button type="button" className="secondary" onClick={() => setConfirming(false)}>
            Keep it
          </Button>
          <Button type="button" onClick={remove}>
            Delete draft
          </Button>
        </div>
      ) : (
        <Button type="button" className="secondary block" onClick={() => setConfirming(true)}>
          Delete draft
        </Button>
      )}
      {error && <p className="error">{error}</p>}

      <DetailsCard item={item} />
    </>
  );
}
