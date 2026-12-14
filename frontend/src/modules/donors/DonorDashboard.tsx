// Your donations (PRD EPIC 2): the donor's own items, a status bar that
// filters them, sorting by delivery date, five items a page, and the empty states.

import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";

import Button from "../../common/components/Button";
import Card from "../../common/components/Card";
import StatusBadge, { StageIcon } from "../../common/components/StatusBadge";
import { api } from "../../common/api";
import { todaySgt } from "../../common/dates";
import { useAuth } from "../../app/AuthProvider";
import {
  DONOR_STAGES,
  STAGE_LABELS,
  type DonorStage,
  type FurnitureView,
  type MyFurnitureResponse,
} from "../../common/dto/FurnitureDTO";
import { itemHeader, itemSubHeader } from "../../common/furnitureHeader";
import { primaryPhoto } from "./useDonorFurniture";
import "./DonorFurniture.css";

export const PAGE_SIZE = 5;
// Stages where the deliver-by date still matters.
const OPEN_STAGES: DonorStage[] = ["submitted", "matched", "to_deliver", "in_delivery"];

// Days until the deliver-by date (negative once passed), or null when there is none.
export function daysLeft(item: Pick<FurnitureView, "expectedDeliveryDate">, today = todaySgt()) {
  if (!item.expectedDeliveryDate) return null;
  const due = Date.parse(`${item.expectedDeliveryDate.slice(0, 10)}T00:00:00Z`);
  const now = Date.parse(`${today}T00:00:00Z`);
  return Math.round((due - now) / 86_400_000);
}

// Nearest deliver-by date first; items without one last, newest first among them.
export function byDeliveryDate(a: FurnitureView, b: FurnitureView) {
  const left = a.expectedDeliveryDate ?? "9999-12-31";
  const right = b.expectedDeliveryDate ?? "9999-12-31";
  return left === right ? (b.submittedAt ?? "").localeCompare(a.submittedAt ?? "") : left.localeCompare(right);
}

function DueHint({ item }: { item: FurnitureView }) {
  if (!OPEN_STAGES.includes(item.donorStage)) return null;
  const days = daysLeft(item);
  if (days === null) return null;
  if (days < 0) return <span className="due-hint overdue">Deliver-by date passed</span>;
  if (days <= 3) return <span className="due-hint soon">Due in {days === 0 ? "less than a day" : `${days} day${days === 1 ? "" : "s"}`}</span>;
  return null;
}

export default function DonorDashboard() {
  const { user } = useAuth();

  const [data, setData] = useState<MyFurnitureResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState<DonorStage | null>(null);
  const [sortByDate, setSortByDate] = useState(false);
  const [page, setPage] = useState(1);

  useEffect(() => {
    if (!user) {
      setLoading(false);
      return;
    }

    async function loadDonations() {
      try {
        setLoading(true);
        setError("");
        setData(await api<MyFurnitureResponse>("/api/furniture/mine"));
      } catch (err) {
        console.error("Could not load donor donations:", err);
        setError("We could not load your donations.");
      } finally {
        setLoading(false);
      }
    }

    loadDonations();
  }, [user]);

  const donations = data?.items ?? [];
  const shown = useMemo(() => {
    const filtered = filter ? donations.filter((item) => item.donorStage === filter) : donations;
    return sortByDate ? [...filtered].sort(byDeliveryDate) : filtered;
  }, [donations, filter, sortByDate]);
  const pages = Math.max(1, Math.ceil(shown.length / PAGE_SIZE));
  const pageItems = shown.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  function chooseFilter(stage: DonorStage | null) {
    setFilter((current) => (current === stage ? null : stage));
    setPage(1);
  }

  if (!loading && !error && donations.length === 0) {
    return (
      <main className="page">
        <Card>
          <h1>Your donations.</h1>
          <p>You haven&rsquo;t offered any furniture yet.</p>
          <h2>Want to find out what our beneficiaries are looking for?</h2>
          <div className="actions">
            <Link className="button secondary" to="/wishlist">
              See the wishlist
            </Link>
            <Link className="button" to="/donate">
              Start my first donation
            </Link>
          </div>
        </Card>
      </main>
    );
  }

  return (
    <main className="page">
      <div className="page-heading">
        <div>
          <h1>Your donations.</h1>
          <p>Track what you have offered and where each item is in the process.</p>
        </div>

        <Link className="button" to="/donate">
          I want to donate
        </Link>
      </div>

      <div className="stage-counters" role="group" aria-label="Filter by status">
        <button
          type="button"
          className={`stage-counter ${filter === null ? "active" : ""}`}
          aria-pressed={filter === null}
          onClick={() => chooseFilter(null)}
        >
          <strong>{donations.length}</strong>
          <span>All</span>
        </button>
        {DONOR_STAGES.map((stage) => (
          <button
            type="button"
            className={`stage-counter ${filter === stage ? "active" : ""}`}
            key={stage}
            aria-pressed={filter === stage}
            onClick={() => chooseFilter(stage)}
          >
            <strong>{data?.counts[stage] ?? 0}</strong>
            <span>
              <StageIcon stage={stage} /> {STAGE_LABELS[stage]}
            </span>
          </button>
        ))}
      </div>

      <section>
        <div className="page-heading">
          <div>
            <h2>Your items{filter ? `: ${STAGE_LABELS[filter]}` : ""}</h2>
          </div>
          <Button
            type="button"
            className={sortByDate ? "" : "secondary"}
            aria-pressed={sortByDate}
            onClick={() => {
              setSortByDate((current) => !current);
              setPage(1);
            }}
          >
            Sort by delivery date
          </Button>
        </div>

        {loading && <p>Loading your donations...</p>}

        {error && <p className="error">{error}</p>}

        {!loading && !error && shown.length === 0 && (
          <Card>
            <h3>No donations here yet.</h3>
            <Link className="button" to="/wishlist">
              Find out what our beneficiaries are looking for
            </Link>
          </Card>
        )}

        {!loading && !error && shown.length > 0 && (
          <div className="donation-rows">
            {pageItems.map((donation) => {
              const photo = primaryPhoto(donation);
              const to =
                donation.donorStage === "drafts" ? `/donate?draft=${donation.id}` : `/donor/furniture/${donation.id}`;

              return (
                <Link key={donation.id} className="donation-row" to={to}>
                  {photo ? <img src={photo.url} alt="" /> : <div className="donation-row-photo" />}

                  <div>
                    <h3>{itemHeader(donation)}</h3>
                    <p>{itemSubHeader(donation) || "—"}</p>
                    {donation.private?.pickupAddress && <p>Pick up: {donation.private.pickupAddress}</p>}
                    <DueHint item={donation} />
                  </div>

                  <StatusBadge stage={donation.donorStage} listed={donation.status === "available"} />
                </Link>
              );
            })}
          </div>
        )}

        {pages > 1 && (
          <nav className="pagination" aria-label="Pages">
            <button type="button" disabled={page === 1} onClick={() => setPage(page - 1)}>
              ‹ Previous
            </button>
            {Array.from({ length: pages }, (_, index) => index + 1).map((number) => (
              <button
                type="button"
                key={number}
                aria-current={number === page ? "page" : undefined}
                className={number === page ? "current" : ""}
                onClick={() => setPage(number)}
              >
                {number}
              </button>
            ))}
            <button type="button" disabled={page === pages} onClick={() => setPage(page + 1)}>
              Next ›
            </button>
          </nav>
        )}
      </section>
    </main>
  );
}



