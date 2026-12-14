// What's available (PRD EPIC 10b): available donations, each with a photo,
// filtered by furniture type and sorted by date. Anyone can browse; the full
// details and "I want this" need a login. A sticky bar invites social workers
// who can't find what they need to add a request to the wishlist.

import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../../common/api";
import { useAuth } from "../../app/AuthProvider";
import { useFormConfig } from "../../app/FormConfigContext";
import LoadingSpinner from "../../common/components/LoadingSpinner";
import SelectField from "../../common/components/SelectField";
import type { FurnitureView } from "../../common/dto/FurnitureDTO";
import FurnitureCard, { primaryPhotoOf } from "./FurnitureCard";

const SORTS = [
  { value: "soonest", label: "Needs collecting soonest" },
  { value: "newest", label: "Newest first" },
];

export default function FurnitureList() {
  const { user, role } = useAuth();
  const { categoryLabels } = useFormConfig();

  const [items, setItems] = useState<FurnitureView[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [category, setCategory] = useState("");
  const [sort, setSort] = useState("soonest");

  useEffect(() => {
    setLoading(true);
    setError(false);
    api<FurnitureView[]>("/api/furniture?status=available")
      // Every listing shows a photo; one without is left out (PRD EPIC 10b).
      .then((listed) => setItems(listed.filter((item) => primaryPhotoOf(item))))
      .catch((err) => {
        console.error("Failed to load available furniture:", err);
        setError(true);
      })
      .finally(() => setLoading(false));
  }, [attempt]);

  const categoryOptions = useMemo(
    () =>
      [...new Set(items.flatMap((item) => (item.categories?.length ? item.categories : [item.category])))].map(
        (value) => {
          const label = categoryLabels[value] ?? value;
          return { value, label: label.charAt(0).toUpperCase() + label.slice(1) };
        },
      ),
    [items, categoryLabels],
  );

  const shown = useMemo(() => {
    const filtered = category
      ? items.filter((item) => item.category === category || item.categories?.includes(category))
      : items;
    const by =
      sort === "newest"
        ? (a: FurnitureView, b: FurnitureView) => (b.createdAt ?? "").localeCompare(a.createdAt ?? "")
        : (a: FurnitureView, b: FurnitureView) =>
            (a.expectedDeliveryDate ?? "9999").localeCompare(b.expectedDeliveryDate ?? "9999");
    return [...filtered].sort(by);
  }, [items, category, sort]);

  // Guests log in first and come back to the item; signed-in visitors open it.
  function wantThis(item: FurnitureView) {
    const page = `/furniture/${item.id}`;
    return user ? (
      <Link className="button" to={page}>
        I want this
      </Link>
    ) : (
      <Link className="button" to="/login" state={{ from: page }}>
        I want this
      </Link>
    );
  }

  const showWishlistBar = !user || role === "social_worker" || role === "admin";

  return (
    <main className="page">
      <div className="page-heading">
        <div>
          <h1>What&rsquo;s available.</h1>
          <p>See furniture that is available for donation.</p>
        </div>
      </div>

      {loading ? (
        <LoadingSpinner />
      ) : error ? (
        <div className="empty">
          <h2>Something went wrong.</h2>
          <p>We couldn&rsquo;t load the furniture.</p>
          <button type="button" className="button secondary" onClick={() => setAttempt((count) => count + 1)}>
            Try again
          </button>
        </div>
      ) : items.length === 0 ? (
        <div className="empty">
          <h2>No available items yet.</h2>
          <p>New donations will appear here after review.</p>
        </div>
      ) : (
        <>
          <div className="list-filters" role="group" aria-label="Filter and sort">
            <SelectField
              label="Furniture type"
              value={category}
              placeholder="All types"
              options={categoryOptions}
              onChange={setCategory}
            />
            <SelectField label="Sort by" value={sort} placeholder="Sort by" options={SORTS} onChange={setSort} />
          </div>

          {shown.length === 0 ? (
            <div className="empty">
              <h2>Nothing matches this type yet.</h2>
              <button type="button" className="button secondary" onClick={() => setCategory("")}>
                Show all types
              </button>
            </div>
          ) : (
            <div className="grid">
              {shown.map((item) => (
                <FurnitureCard key={item.id} item={item} to={`/furniture/${item.id}`} footer={wantThis(item)} />
              ))}
            </div>
          )}
        </>
      )}

      {showWishlistBar && (
        <div className="list-sticky-bar">
          <p>Unable to find what you are looking for? Update our wishlist!</p>
          <Link className="button" to="/cases/new">
            {user ? "Add a request" : "Log in to add a request"}
          </Link>
        </div>
      )}
    </main>
  );
}
