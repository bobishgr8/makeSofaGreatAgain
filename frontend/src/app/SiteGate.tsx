import { FormEvent, ReactNode, useCallback, useEffect, useState } from "react";

import { API_URL, SITE_LOCKED_EVENT } from "../common/api";
import Button from "../common/components/Button";
import FormField from "../common/components/FormField";
import LoadingSpinner from "../common/components/LoadingSpinner";
import "../common/styles/pages.css";

type Gate = "checking" | "locked" | "open";

// The pilot's shared password (backend/app/site_lock.py). Shown before anything
// else, sign-in included, while SITE_PASSWORD is set on the backend; renders
// the app straight away when it isn't.
export default function SiteGate({ children }: { children: ReactNode }) {
  const [gate, setGate] = useState<Gate>("checking");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const check = useCallback(() => {
    fetch(`${API_URL}/api/site/status`, { credentials: "include" })
      .then((response) => (response.ok ? response.json() : Promise.reject()))
      .then((status: { unlocked: boolean }) => setGate(status.unlocked ? "open" : "locked"))
      // Backend unreachable: let the app load and show its own errors.
      .catch(() => setGate("open"));
  }, []);

  useEffect(() => {
    check();
    // Any API call refused with "site_locked" (cookie expired, password changed).
    const relock = () => setGate("locked");
    window.addEventListener(SITE_LOCKED_EVENT, relock);
    return () => window.removeEventListener(SITE_LOCKED_EVENT, relock);
  }, [check]);

  async function unlock(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError("");
    const password = String(new FormData(event.currentTarget).get("password") ?? "");
    try {
      const response = await fetch(`${API_URL}/api/site/unlock`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password }),
      });
      if (response.ok) return setGate("open");
      const body = await response.json().catch(() => ({}));
      setError(body.error ?? "We couldn't unlock the site. Please try again.");
    } catch {
      setError("We couldn't reach Refurbish. Please check your connection.");
    } finally {
      setSubmitting(false);
    }
  }

  if (gate === "checking") return <LoadingSpinner />;
  if (gate === "open") return <>{children}</>;

  return (
    <main className="page">
      <div className="page-heading">
        <span className="page-eyebrow">Private pilot</span>
        <h1>
          <span className="page-underline">Refurbish</span> is invite-only for now.
        </h1>
        <p>Enter the password the team shared with you.</p>
      </div>

      <form className="form" onSubmit={unlock}>
        <div className="form-grid">
          <FormField label="Password">
            <input name="password" type="password" autoComplete="current-password" required autoFocus />
          </FormField>
        </div>
        {error && <p className="error">{error}</p>}
        <div className="actions">
          <Button type="submit" disabled={submitting}>
            {submitting ? "Checking..." : "Continue"}
          </Button>
        </div>
      </form>
    </main>
  );
}
