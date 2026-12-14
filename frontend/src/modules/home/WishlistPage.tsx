// The public wishlist (PRD EPIC 10c): what families supported by social
// workers need now, filtered by furniture type, area and urgency, with
// "I want to donate" leading to login (the donor form is for donors only).

import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../../common/api";
import { useFormConfig } from "../../app/FormConfigContext";
import LoadingSpinner from "../../common/components/LoadingSpinner";
import SelectField from "../../common/components/SelectField";
import type { WishlistItem } from "../../common/dto/WishlistItemDTO";
import WishCard from "./WishCard";
import "./LandingPage.css";

const ANY = "";

export default function WishlistPage() {
  const { categoryLabels } = useFormConfig();

  const [items, setItems] = useState<WishlistItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [category, setCategory] = useState(ANY);
  const [area, setArea] = useState(ANY);
  const [urgentOnly, setUrgentOnly] = useState(ANY);

  useEffect(() => {
    setLoading(true);
    setError("");
    api<WishlistItem[]>("/api/cases/wishlist")
      .then(setItems)
      .catch((err) => {
        console.error("Failed to load the wishlist:", err);
        setError("We couldn't load the wishlist.");
      })
      .finally(() => setLoading(false));
  }, [attempt]);

  // Only offer the types and areas that are on the list.
  const categoryOptions = useMemo(
    () =>
      [...new Set(items.map((item) => item.category))].map((value) => {
        const label = categoryLabels[value] ?? value;
        return { value, label: label.charAt(0).toUpperCase() + label.slice(1) };
      }),
    [items, categoryLabels],
  );
  const areaOptions = useMemo(
    () => [...new Set(items.map((item) => item.neighbourhood).filter(Boolean) as string[])].sort(),
    [items],
  );

  const shown = items.filter(
    (item) =>
      (!category || item.category === category) &&
      (!area || item.neighbourhood === area) &&
      (!urgentOnly || item.urgent),
  );
  const filtered = Boolean(category || area || urgentOnly);

  return (
    <main className="page">
      <div className="page-heading">
        <div>
          <h1>Wishlist.</h1>
          <p>
            Real, current needs from families supported by our social workers. If something close to this is sitting
            unused at home, it could be exactly what one of them is waiting for.
          </p>
        </div>

        <div className="actions">
          <Link className="button" to="/donate">
            I want to donate
          </Link>
        </div>
      </div>

      {loading ? (
        <LoadingSpinner />
      ) : error ? (
        <div className="empty">
          <h2>Something went wrong.</h2>
          <p>{error}</p>
          <button type="button" className="button secondary" onClick={() => setAttempt((count) => count + 1)}>
            Try again
          </button>
        </div>
      ) : items.length === 0 ? (
        <div className="empty">
          <h2>No open needs right now.</h2>
          <p>
            Every request is currently matched or closed. Check back soon, or browse{" "}
            <Link to="/furniture">what's available</Link> in the meantime.
          </p>
        </div>
      ) : (
        <>
          <div className="list-filters" role="group" aria-label="Filter the wishlist">
            <SelectField
              label="Furniture type"
              value={category}
              placeholder="All types"
              options={categoryOptions}
              onChange={setCategory}
            />
            <SelectField
              label="Area"
              value={area}
              placeholder="All areas"
              options={areaOptions}
              onChange={setArea}
            />
            <SelectField
              label="Urgency"
              value={urgentOnly}
              placeholder="All requests"
              options={[{ value: "urgent", label: "Urgent only (7 days or less)" }]}
              onChange={setUrgentOnly}
            />
          </div>

          {shown.length === 0 ? (
            <div className="empty">
              <h2>Nothing matches these filters.</h2>
              {filtered && (
                <button
                  type="button"
                  className="button secondary"
                  onClick={() => {
                    setCategory(ANY);
                    setArea(ANY);
                    setUrgentOnly(ANY);
                  }}
                >
                  Clear filters
                </button>
              )}
            </div>
          ) : (
            <div className="landing-listings-grid">
              {shown.map((item, index) => (
                <WishCard key={`${item.category}-${item.neighbourhood}-${index}`} item={item} categoryLabels={categoryLabels} />
              ))}
            </div>
          )}
        </>
      )}
    </main>
  );
}
