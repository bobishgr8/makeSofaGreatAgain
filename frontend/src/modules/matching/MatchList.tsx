import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { api } from "../../common/api";
import { formatDate } from "../../common/dates";
import LoadingSpinner from "../../common/components/LoadingSpinner";
import MatchCard from "./MatchCard";
import FurnitureCard from "../furniture/FurnitureCard";
import type { FurnitureView } from "../../common/dto/FurnitureDTO";
import { useFurnitureAction } from "../../common/hooks/useFurnitureAction";
import type { Suggestion } from "../../common/dto/MatchDTO";
import ProfilePrompt, {
  type SocialWorkerProfile,
} from "../socialWorkers/ProfilePrompt";

type Mode = "matches" | "browse" | "saved";

const SAVED_KEY = "refurbish-saved-furniture";

export default function MatchList() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();

  const caseId = searchParams.get("case");

  const [mode, setMode] = useState<Mode>(
    caseId ? "matches" : "browse",
  );

  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);
  const [nextAvailable, setNextAvailable] = useState<string | null>(null);
  const [furniture, setFurniture] = useState<FurnitureView[]>([]);
  const [savedIds, setSavedIds] = useState<string[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [profile, setProfile] = useState<SocialWorkerProfile | null>(null);

  // A request needs the organisation and WhatsApp number the donor will see,
  // so ask for them here rather than letting the request fail.
  useEffect(() => {
    api<SocialWorkerProfile>("/api/social-workers/me")
      .then(setProfile)
      .catch(() => {});
  }, []);

  const profileComplete = Boolean(profile?.organisation && profile?.whatsapp);

  useEffect(() => {
    const stored = localStorage.getItem(SAVED_KEY);

    if (!stored) {
      return;
    }

    try {
      setSavedIds(JSON.parse(stored));
    } catch {
      localStorage.removeItem(SAVED_KEY);
    }
  }, []);

  useEffect(() => {
    if (caseId) {
      void loadSuggestions(caseId);
      return;
    }

    void loadFurniture();
  }, [caseId]);

  // Read-only: the server ranks what is available right now. A match only
  // exists once an item is requested.
  async function loadSuggestions(selectedCaseId: string) {
    try {
      setLoading(true);
      setError("");

      const found = await api<Suggestion[]>(
        `/api/matches/suggestions?caseId=${encodeURIComponent(selectedCaseId)}`,
      );
      setSuggestions(found);
      setMode("matches");
      setNextAvailable(null);
      // With nothing requestable now, say when something may free up.
      if (!found.some((suggestion) => !suggestion.waitlist && suggestion.verdict === "eligible")) {
        api<{ nextAvailable: string | null }>(
          `/api/matches/next-available?caseId=${encodeURIComponent(selectedCaseId)}`,
        )
          .then((result) => setNextAvailable(result.nextAvailable))
          .catch(() => setNextAvailable(null));
      }
    } catch (err) {
      console.error("Failed to load suggestions:", err);

      setError(
        "We couldn't find furniture matches for this case.",
      );
    } finally {
      setLoading(false);
    }
  }

  // Most often someone else requested the item first, so show what is left.
  function requestFailed(message: string) {
    const sentence = /[.!?]$/.test(message) ? message : `${message}.`;
    setNotice(`${sentence} The list has been refreshed.`);
    if (caseId) void loadSuggestions(caseId);
  }

  async function loadFurniture() {
    try {
      setLoading(true);
      setError("");

      const items = await api<FurnitureView[]>(
        "/api/furniture?status=available",
      );

      setFurniture(items);
    } catch (err) {
      console.error("Failed to load furniture:", err);

      setError(
        "We couldn't load the available furniture.",
      );
    } finally {
      setLoading(false);
    }
  }

  function toggleSaved(furnitureId: string) {
    setSavedIds((current) => {
      const next = current.includes(furnitureId)
        ? current.filter((id) => id !== furnitureId)
        : [...current, furnitureId];

      localStorage.setItem(
        SAVED_KEY,
        JSON.stringify(next),
      );

      return next;
    });
  }

  const savedFurniture = useMemo(
    () =>
      furniture.filter((item) =>
        savedIds.includes(item.id),
      ),
    [furniture, savedIds],
  );

  // Opened from a case: the catalogue can request items for it too.
  const requestProps: RequestProps | undefined = caseId
    ? {
        caseId,
        suggestions: new Map(suggestions.map((suggestion) => [suggestion.furniture.id, suggestion])),
        canRequest: profileComplete,
        onRequested: () => navigate("/workspace"),
        onFailed: (message) => {
          requestFailed(message);
          void loadFurniture();
        },
      }
    : undefined;

  function changeMode(nextMode: Mode) {
    setMode(nextMode);

    if (
      (nextMode === "browse" ||
        nextMode === "saved") &&
      furniture.length === 0
    ) {
      void loadFurniture();
    }
  }

  return (
    <main className="page">
      <div className="page-heading">
        <div>
          <h1>
            {caseId
              ? "Furniture matching."
              : "Furniture browser."}
          </h1>

          <p>
            {caseId
              ? "Review ranked suggestions or browse the full catalogue yourself."
              : "Browse available furniture and save useful items for later."}
          </p>
        </div>

        <div className="actions">
          {caseId && (
            <Link
              className="button secondary"
              to="/workspace"
            >
              Back to cases
            </Link>
          )}
        </div>
      </div>

      <div className="match-tabs">
        {caseId && (
          <button
            type="button"
            className={
              mode === "matches"
                ? "button"
                : "button secondary"
            }
            onClick={() => changeMode("matches")}
          >
            Suggested matches
          </button>
        )}

        <button
          type="button"
          className={
            mode === "browse"
              ? "button"
              : "button secondary"
          }
          onClick={() => changeMode("browse")}
        >
          Browse furniture
        </button>

        <button
          type="button"
          className={
            mode === "saved"
              ? "button"
              : "button secondary"
          }
          onClick={() => changeMode("saved")}
        >
          Saved ({savedIds.length})
        </button>
      </div>

      {error && (
        <div className="empty">
          <h2>Something went wrong.</h2>
          <p>{error}</p>
        </div>
      )}

      {caseId && profile && !profileComplete && (
        <ProfilePrompt
          profile={profile}
          onSaved={(saved) => {
            setProfile(saved);
            setNotice("");
          }}
        />
      )}

      {notice && <p className="error-text">{notice}</p>}

      {loading ? (
        <LoadingSpinner />
      ) : (
        <>
          {mode === "matches" && caseId && (
            <MatchResults
              suggestions={suggestions}
              nextAvailable={nextAvailable}
              caseId={caseId}
              canRequest={profileComplete}
              onRequested={() => navigate("/workspace")}
              onFailed={requestFailed}
            />
          )}

          {mode === "browse" && (
            <FurnitureBrowser
              items={furniture}
              savedIds={savedIds}
              onToggleSaved={toggleSaved}
              request={requestProps}
            />
          )}

          {mode === "saved" && (
            <FurnitureBrowser
              items={savedFurniture}
              savedIds={savedIds}
              onToggleSaved={toggleSaved}
              request={requestProps}
              savedMode
            />
          )}
        </>
      )}
    </main>
  );
}

function MatchResults({
  suggestions,
  nextAvailable,
  caseId,
  canRequest,
  onRequested,
  onFailed,
}: {
  suggestions: Suggestion[];
  nextAvailable: string | null;
  caseId: string;
  canRequest: boolean;
  onRequested: () => void;
  onFailed: (message: string) => void;
}) {
  const [showWeak, setShowWeak] = useState(false);
  const nextNote = nextAvailable ? (
    <p className="muted-text">
      Something this case needs may become available around {formatDate(nextAvailable)}.
      Check back then, or join a waitlist below.
    </p>
  ) : null;

  if (!suggestions.length) {
    return (
      <div className="empty">
        <h2>No suitable matches found.</h2>

        <p>
          Nothing available fits this case right now. Try browsing the
          available furniture manually.
        </p>
        {nextNote}
      </div>
    );
  }

  // Groups, ranked by score within each (backend/app/matching.py): Matches
  // (strong, then weak ones below the minimum score), then Waiting for admin
  // review (not requestable yet). Items that fail a hard rule are not sent.
  // Then items held for another case that this case can join the waitlist for.
  const available = suggestions.filter((suggestion) => !suggestion.waitlist);
  const queued = suggestions.filter((suggestion) => suggestion.waitlist);
  const matches = available.filter((suggestion) => suggestion.verdict === "eligible");
  const review = available.filter((suggestion) => suggestion.verdict === "needs_review");
  const strong = matches.filter((suggestion) => !suggestion.weak);
  const weak = matches.filter((suggestion) => suggestion.weak);
  const shown = showWeak ? [...strong, ...weak] : strong;

  const cards = (group: Suggestion[], ranked = false) => (
    <div className="grid match-grid">
      {group.map((suggestion, index) => (
        <MatchCard
          key={suggestion.furniture.id}
          suggestion={suggestion}
          caseId={caseId}
          rank={ranked ? index + 1 : undefined}
          canRequest={canRequest}
          onRequested={onRequested}
          onFailed={onFailed}
        />
      ))}
    </div>
  );

  return (
    <section>
      <div className="section-heading">
        <div>
          <h2>Suggested matches</h2>

          <p className="muted-text">
            {strong.length
              ? `${strong.length} strong ${strong.length === 1 ? "match" : "matches"} for this case, ranked by how well it fits the request and how easy delivery is.`
              : "No strong matches for this case right now."}
          </p>
          {!matches.length && nextNote}
        </div>
      </div>

      {shown.length > 0 && cards(shown, true)}

      {weak.length > 0 && (
        <div className="actions">
          <button
            type="button"
            className="button secondary"
            onClick={() => setShowWeak((current) => !current)}
          >
            {showWeak
              ? "Hide weaker matches"
              : `Show ${weak.length} weaker ${weak.length === 1 ? "match" : "matches"}`}
          </button>
        </div>
      )}

      {review.length > 0 && (
        <>
          <div className="section-heading">
            <div>
              <h2>Waiting for admin review ({review.length})</h2>
              <p className="muted-text">
                These could suit the case, but an admin has to check something
                about the item with the donor first. Each card says what.
              </p>
            </div>
          </div>

          {cards(review)}
        </>
      )}

      {queued.length > 0 && (
        <>
          <div className="section-heading">
            <div>
              <h2>Join a waitlist</h2>
              <p className="muted-text">
                These fit the case but are already requested. If one becomes
                free, the first case in line is matched to it.
              </p>
            </div>
          </div>

          {cards(queued)}
        </>
      )}
    </section>
  );
}

type RequestProps = {
  caseId: string;
  // This case's suggestions by item, so the catalogue can say why an item
  // cannot be requested yet.
  suggestions: Map<string, Suggestion>;
  canRequest: boolean;
  onRequested: () => void;
  onFailed: (message: string) => void;
};

function RequestButton({ item, request }: { item: FurnitureView; request: RequestProps }) {
  const { run, pending } = useFurnitureAction(item, request.onRequested);

  // The server only offers accept_match to an approved social worker.
  if (!item.allowedActions?.includes("accept_match")) return null;

  const suggestion = request.suggestions.get(item.id);
  const open = (suggestion?.checks ?? []).filter((check) => check.verdict !== "eligible");
  if (suggestion?.verdict === "ineligible") {
    return (
      <div>
        <p className="muted-text">Not suitable for this case:</p>
        <ul className="match-reasons">
          {open.map((check) => <li key={check.rule + check.reason}>{check.reason}</li>)}
        </ul>
      </div>
    );
  }
  if (suggestion?.verdict === "needs_review") {
    return (
      <div>
        <p className="muted-text">Waiting for an admin to check:</p>
        <ul className="match-reasons">
          {open.map((check) => <li key={check.rule + check.reason}>{check.reason}</li>)}
        </ul>
        <button type="button" className="button" disabled>
          Request for this case
        </button>
      </div>
    );
  }

  return (
    <button
      type="button"
      className="button"
      disabled={pending || !request.canRequest}
      title={request.canRequest ? undefined : "Save your organisation and WhatsApp number first"}
      onClick={async () => {
        const failure = await run("accept_match", { caseId: request.caseId });
        if (failure) request.onFailed(failure);
      }}
    >
      {pending ? "Requesting..." : "Request for this case"}
    </button>
  );
}

function FurnitureBrowser({
  items,
  savedIds,
  onToggleSaved,
  request,
  savedMode = false,
}: {
  items: FurnitureView[];
  savedIds: string[];
  onToggleSaved: (id: string) => void;
  request?: RequestProps;
  savedMode?: boolean;
}) {
  if (!items.length) {
    return (
      <div className="empty">
        <h2>
          {savedMode
            ? "Nothing saved yet."
            : "No furniture available."}
        </h2>

        <p>
          {savedMode
            ? "Save interesting furniture while browsing and it will appear here."
            : "New approved furniture will appear here."}
        </p>
      </div>
    );
  }

  return (
    <section>
      <div className="section-heading">
        <div>
          <h2>
            {savedMode
              ? "Saved furniture"
              : "Available furniture"}
          </h2>

          <p className="muted-text">
            {savedMode
              ? "Items you've bookmarked for later."
              : "Browse all currently available donations."}
          </p>
        </div>
      </div>

      <div className="grid furniture-browser-grid">
        {items.map((item) => {
          const saved = savedIds.includes(item.id);

          return (
            <div
              className="browse-card"
              key={item.id}
            >
              <FurnitureCard item={item} />

              {request && <RequestButton item={item} request={request} />}

              <button
                type="button"
                className={
                  saved
                    ? "button"
                    : "button secondary"
                }
                onClick={() =>
                  onToggleSaved(item.id)
                }
              >
                {saved
                  ? "Saved"
                  : "Save furniture"}
              </button>
            </div>
          );
        })}
      </div>
    </section>
  );
}