import { ReactNode, useEffect, useState } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "./AuthProvider";

type Props = {
  children: ReactNode;
  roles?: string[];
  requireApproval?: boolean;
};

export default function ProtectedRoute({
  children,
  roles,
  requireApproval = false,
}: Props) {
  const { user, loading } = useAuth();
  const location = useLocation();

  // The decision is kept with the user it was made for. While Firebase is
  // still restoring the session the user is null; a "no" from then must not
  // be applied to the user who loads a moment later (it sent approved
  // social workers to /unauthorized on a page reload).
  const [decision, setDecision] = useState<{ uid: string; ok: boolean } | null>(null);

  useEffect(() => {
    let mounted = true;
    if (loading || !user) return;
    const current = user;
    // Same answer, same object: `roles` is a new array each render, so a new
    // object here would re-render and re-run this effect without end.
    const decide = (uid: string, ok: boolean) =>
      setDecision((previous) => (previous && previous.uid === uid && previous.ok === ok ? previous : { uid, ok }));

    async function checkAuthorization() {
      try {
        // Claims (role, approval) live in the ID token, which Firebase caches
        // for up to an hour. When the cached token says no, fetch a fresh one
        // once: an admin may just have assigned the role or approved the account.
        const allowed = (claims: Record<string, unknown>) => {
          const role = claims.role as string | undefined;
          const approval = claims.approval as string | undefined;
          if (roles && roles.length > 0 && (!role || !roles.includes(role))) {
            return false;
          }
          return !(requireApproval && role === "social_worker" && approval !== "approved");
        };

        let ok = allowed((await current.getIdTokenResult()).claims);
        if (!ok) ok = allowed((await current.getIdTokenResult(true)).claims);

        if (mounted) decide(current.uid, ok);
      } catch (err) {
        console.error(
          "Authorization check failed:",
          err,
        );

        if (mounted) decide(current.uid, false);
      }
    }

    checkAuthorization();

    return () => {
      mounted = false;
    };
  }, [user, loading, roles, requireApproval]);

  if (loading) {
    return <div>Loading...</div>;
  }

  // Not authenticated
  if (!user) {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: `${location.pathname}${location.search}` }}
      />
    );
  }

  if (!decision || decision.uid !== user.uid) {
    return <div>Loading...</div>;
  }

  // Authenticated but insufficient permissions
  if (!decision.ok) {
    return <Navigate to="/unauthorized" replace />;
  }

  return <>{children}</>;
}