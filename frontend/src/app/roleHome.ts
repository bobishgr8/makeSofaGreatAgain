// Where each role lands, and which pages a role may open. Used after logging in
// (a donor lands on Your donations, PRD EPIC 2) and by the Access denied page.
// The routes themselves still check roles (app/router.tsx ProtectedRoute).

import type { Role } from "./AuthProvider";

const HOME: Record<Role, string> = {
  donor: "/donor",
  social_worker: "/workspace",
  admin: "/admin",
};

// Pages limited to some roles; any other page is open to everyone.
const LIMITED: Array<[RegExp, Role[]]> = [
  [/^\/(donor|donate|furniture\/new|thanks)(\/|$|\?)/, ["donor", "admin"]],
  [/^\/(workspace|cases|matches)(\/|$|\?)/, ["social_worker", "admin"]],
  [/^\/admin(\/|$|\?)/, ["admin"]],
  [/^\/profile(\/|$|\?)/, ["donor", "social_worker", "admin"]],
];

export function homeFor(role: Role | null | undefined): string {
  return role ? HOME[role] : "/furniture";
}

export function mayOpen(role: Role | null | undefined, path: string): boolean {
  const limited = LIMITED.find(([pattern]) => pattern.test(path));
  return !limited || (Boolean(role) && limited[1].includes(role as Role));
}

// The page to open after logging in: the one the visitor was sent away from,
// if their role may open it, otherwise their home. A stale link to another
// role's page (e.g. /workspace for a donor) no longer ends on Access denied.
export function afterLogin(role: Role | null | undefined, from?: string | null): string {
  if (from && !/^\/(login|register|unauthorized)/.test(from) && from !== "/" && mayOpen(role, from)) return from;
  return homeFor(role);
}
