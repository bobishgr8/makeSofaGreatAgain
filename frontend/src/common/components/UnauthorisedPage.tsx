import { Link } from "react-router-dom";

import { useAuth } from "../../app/AuthProvider";
import { homeFor } from "../../app/roleHome";

export default function UnauthorisedPage() {
  const { role } = useAuth();
  const home = homeFor(role);
  const label =
    role === "donor" ? "Go to your donations" : role === "social_worker" ? "Go to your cases" : role === "admin" ? "Go to admin" : "See what's available";

  return (
    <main className="page">
      <div className="page-heading">
        <h1>This page isn't for your account.</h1>
        <p>You don't have permission to open this page.</p>
      </div>

      <div className="actions">
        <Link className="button" to={home}>
          {label}
        </Link>
      </div>
    </main>
  );
}
