import { ReportedIssue } from "../../common/conditionIssues";
import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { useAuth } from "../../app/AuthProvider";
import { api } from "../../common/api";
import LoadingSpinner from "../../common/components/LoadingSpinner";
import StatusBadge from "../../common/components/StatusBadge";
import { itemFacts } from "../../common/donationSpec";
import { CONDITION_LABELS, type Furniture } from "../../common/dto/FurnitureDTO";


export default function FurnitureDetailsPage() {
  const { id } = useParams<{ id: string }>();
  const { user } = useAuth();
  const location = useLocation();
  const [item, setItem] = useState<Furniture | null>(null);
  const [loading, setLoading] = useState(true);
    
  useEffect(() => {
    if (!id) return;

    // A donor's contact details are never shown here: a matched donor reaches
    // the social worker on WhatsApp from their own donation page.
    api<Furniture>(`/api/furniture/${id}`)
      .then(setItem)
      .catch(() => setItem(null))
      .finally(() => setLoading(false));
  }, [id]);

  if (loading) {
    return <LoadingSpinner />;
  }

  if (!item) {
    return (
      <main className="page">
        <h1>Furniture not found.</h1>
      </main>
    );
  }

  const primaryPhoto =
    item.photos?.find((photo) => photo.isPrimary) ??
    item.photos?.[0];

  const dimensions = item.dimensionsCm;

  const dimensionLabel =
    dimensions?.width != null &&
    dimensions?.height != null &&
    dimensions?.depth != null
      ? `${dimensions.width} × ${dimensions.height} × ${dimensions.depth} cm`
      : null;

  // PRD EPIC 10b: before login a visitor sees what the item is and where,
  // and logs in for the rest.
  if (!user) {
    return (
      <main className="page furniture-details-page">
        {primaryPhoto && <img src={primaryPhoto.url} alt={item.title} className="furniture-details-image" />}
        <section className="furniture-details-section">
          <h1>{item.title}</h1>
          <p>
            {[item.subcategory ?? item.category, item.location?.district].filter(Boolean).join(", ")}
          </p>
          <aside className="page-callout">
            <strong>Log in to see the full details</strong>
            <p>Measurements, condition and collection details are shown to signed-in social workers and donors.</p>
            <p>
              <Link className="button" to="/login" state={{ from: location.pathname }}>
                Log in
              </Link>
            </p>
          </aside>
        </section>
      </main>
    );
  }

  return (
    <main className="page furniture-details-page">
      {primaryPhoto && (
        <img
          src={primaryPhoto.url}
          alt={item.title}
          className="furniture-details-image"
        />
      )}

      <section className="furniture-details-section">
        <div className="furniture-details-heading">
          <div>
            <h1>{item.title}</h1>

            <p>
              {item.subcategory ?? item.category}
            </p>
          </div>

          <StatusBadge status={item.status} />
        </div>

        <p>
          {item.location?.district ?? "ReFurbish network"}
        </p>

        {item.conditionNotes && (
          <p>{item.conditionNotes}</p>
        )}
      </section>

      <section className="furniture-details-section">
        <h2>Item details</h2>

        {dimensionLabel && (
          <DetailRow
            label="Dimensions"
            value={dimensionLabel}
          />
        )}

        <DetailRow
          label="Quantity"
          value={String(item.quantity)}
        />

        <DetailRow
          label="Condition"
          value={CONDITION_LABELS[item.condition] ?? item.condition}
        />

        {itemFacts(item).map((fact) => (
          <DetailRow key={fact.label} label={fact.label} value={fact.value} />
        ))}
        <ReportedIssue item={item} />
      </section>

      <section className="furniture-details-section">
        <h2>Collection</h2>

        <DetailRow
          label="Availability"
          value={item.collection?.availability?.join(", ")}
        />

        <DetailRow
          label="Floor"
          value={
            item.collection?.floor != null
              ? String(item.collection.floor)
              : undefined
          }
        />

        <DetailRow
          label="Lift"
          value={
            item.collection?.hasLift == null
              ? undefined
              : item.collection.hasLift
                ? "Available"
                : "No lift"
          }
        />

        <DetailRow
          label="Fits in lift"
          value={item.collection?.fitsInLift}
        />

        <DetailRow
          label="Disassembly"
          value={item.collection?.disassembly}
        />

        <DetailRow
          label="Delivery"
          value={
            item.collection?.donorCanDeliver == null
              ? undefined
              : item.collection.donorCanDeliver
                ? "Donor can deliver"
                : "Collection required"
          }
        />
      </section>

      <section className="furniture-details-section">
        <h2>Safety</h2>

        <DetailRow
          label="Confirmed safe"
          value={
            item.safety?.donorConfirmedSafe
              ? "Yes"
              : "Not confirmed"
          }
        />

        <DetailRow
          label="Offered free"
          value={
            item.safety?.offeredFree
              ? "Yes"
              : "No"
          }
        />

        <DetailRow
          label="Pet household"
          value={environmentLabel(item.safety?.petHousehold)}
        />

        <DetailRow
          label="Smoking household"
          value={environmentLabel(item.safety?.smokingHousehold)}
        />
      </section>
    </main>
  );
}

function DetailRow({
  label,
  value,
}: {
  label: string;
  value?: string;
}) {
  if (!value) return null;

  return (
    <div className="detail-row">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}
// "yes" / "no" from today's form; an old tick box only ever meant a yes.
function environmentLabel(value: "yes" | "no" | boolean | null | undefined) {
  if (value === "yes" || value === true) return "Yes";
  if (value === "no") return "No";
  return "Not stated";
}
