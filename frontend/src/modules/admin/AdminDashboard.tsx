import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { api, ApiError } from "../../common/api";
import { useFormConfig, type FormConfig } from "../../app/FormConfigContext";
import Button from "../../common/components/Button";
import Card from "../../common/components/Card";
import AdminReviewQueue from "./AdminReviewQueue";
import PlatformDashboard from "./PlatformDashboard";
import type {
  FurnitureAction,
  FurnitureStatus,
  FurnitureView,
} from "../../common/dto/FurnitureDTO";
import { FURNITURE_STATUS_LABELS, FURNITURE_STATUSES } from "../../common/dto/FurnitureDTO";
import { ReportedIssue } from "../../common/conditionIssues";

// Admin overrides that end or undo something, so the server asks why.
const OVERRIDE_ACTIONS = ["withdraw_listing", "release_match", "cancel_delivery"] as const;
type OverrideAction = (typeof OVERRIDE_ACTIONS)[number];
const OVERRIDE_LABELS: Record<OverrideAction, string> = {
  withdraw_listing: "Take listing down",
  release_match: "Release match",
  cancel_delivery: "Cancel delivery",
};

type AdminTab = "dashboard" | "users" | "furniture" | "form";
type RoleFilter = "all" | "donor" | "social_worker" | "admin" | "unassigned";
// "condition_issues": listings with a reported condition issue no admin has
// signed off yet (FurnitureView.conditionToReview).
type FurnitureStatusFilter = "all" | "condition_issues" | FurnitureStatus;

// Mirrors backend/app/lifecycle.py CONDITION_NOTE_MAX.
const CONDITION_NOTE_MAX = 500;

function conditionToReview(item: FurnitureView) {
  return item.conditionToReview ?? [];
}

type UserRow = {
  id: string;
  name: string;
  email: string;
  role?: string;
  approval?: string;
  disabled: boolean;
};

const formFields: Array<keyof FormConfig> = [
  "category",
  "subcategory",
  "title",
  "condition",
  "conditionNotes",
  "quantity",
  "widthCm",
  "depthCm",
  "heightCm",
  "neighbourhood",
  "floor",
  "hasLift",
  "fitsInLift",
  "disassembly",
  "delivery",
  "deadlineType",
  "collectionDeadline",
  "availability",
  "contactName",
  "whatsapp",
  "safeToUse",
  "offeredFree",
  "petHousehold",
  "smokingHousehold",
  "contactConsent",
  "photos",
];

const fieldLabels: Record<keyof FormConfig, string> = {
  category: "Category",
  subcategory: "Type or subtype",
  title: "Listing title",
  condition: "Condition",
  conditionNotes: "Condition note",
  quantity: "Quantity",
  widthCm: "Width",
  depthCm: "Depth",
  heightCm: "Height",
  neighbourhood: "Neighbourhood",
  floor: "Floor",
  hasLift: "Lift available",
  fitsInLift: "Fits in lift",
  disassembly: "Dismantling",
  delivery: "Delivery support",
  deadlineType: "Deadline type",
  collectionDeadline: "Collection date",
  availability: "Availability times",
  contactName: "Contact name",
  whatsapp: "WhatsApp number",
  safeToUse: "Safe to use",
  offeredFree: "Offered free",
  petHousehold: "Pet household",
  smokingHousehold: "Smoking household",
  contactConsent: "Contact consent",
  photos: "Photos",
};

export default function AdminDashboard() {
  const { config, toggleField } = useFormConfig();

  const [tab, setTab] = useState<AdminTab>("dashboard");

  const [users, setUsers] = useState<UserRow[]>([]);
  const [usersLoading, setUsersLoading] = useState(true);
  const [usersError, setUsersError] = useState<string | null>(null);
  const [userSearch, setUserSearch] = useState("");
  const [userRoleFilter, setUserRoleFilter] = useState<RoleFilter>("all");

  const [furniture, setFurniture] = useState<FurnitureView[]>([]);
  const [furnitureLoading, setFurnitureLoading] = useState(true);
  const [furnitureError, setFurnitureError] = useState<string | null>(null);
  const [furnitureSearch, setFurnitureSearch] = useState("");
  // SC-27: per listing, does the photo show the listed item type? Approving a
  // listing with photos needs an answer (lifecycle._guard_approve).
  const [photoMatches, setPhotoMatches] = useState<Record<string, boolean>>({});
  const [furnitureStatusFilter, setFurnitureStatusFilter] =
    useState<FurnitureStatusFilter>("all");
  // The admin's sign-off on a reported condition issue, per listing: required
  // to approve it, or (review_condition) for a listing that is already live.
  const [conditionSignoffs, setConditionSignoffs] = useState<
    Record<string, { accepted: boolean; note: string }>
  >({});
  const [pendingFurnitureId, setPendingFurnitureId] = useState<string | null>(null);
  const [rejecting, setRejecting] = useState<{ id: string; reason: string } | null>(null);
  // An override that needs a reason (EPIC 14): which item, which action.
  const [overriding, setOverriding] = useState<{
    id: string;
    action: OverrideAction;
    reason: string;
  } | null>(null);

  const loadUsers = useCallback(async () => {
    try {
      setUsersLoading(true);
      setUsersError(null);

      const data = await api<UserRow[]>("/auth/users");

      setUsers(data);
    } catch (error) {
      console.error("Failed to load users", error);

      setUsersError(
        "Couldn't load users. Try refreshing.",
      );
    } finally {
      setUsersLoading(false);
    }
  }, []);

  const loadFurniture = useCallback(async () => {
    try {
      setFurnitureLoading(true);
      setFurnitureError(null);

      const data = await api<FurnitureView[]>(
        "/api/furniture/admin/all",
      );

      setFurniture(data);
    } catch (error) {
      console.error(
        "Failed to load furniture",
        error,
      );

      setFurnitureError(
        "Couldn't load furniture listings. Try refreshing.",
      );
    } finally {
      setFurnitureLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadUsers();
    void loadFurniture();
  }, [loadUsers, loadFurniture]);

  async function toggleUserStatus(user: UserRow) {
    const nextDisabled = !user.disabled;

    try {
      await api(`/auth/users/${user.id}/status`, {
        method: "PATCH",
        body: JSON.stringify({
          disabled: nextDisabled,
        }),
      });

      setUsers((current) =>
        current.map((item) =>
          item.id === user.id
            ? {
                ...item,
                disabled: nextDisabled,
              }
            : item,
        ),
      );
    } catch (error) {
      console.error(
        "Failed to update user status",
        error,
      );
    }
  }

  async function runFurnitureAction(
    item: FurnitureView,
    action: FurnitureAction,
    reason?: string,
    extra: Record<string, unknown> = {},
  ) {
    if (pendingFurnitureId) return;
    setPendingFurnitureId(item.id);
    setFurnitureError(null);

    try {
      const updated = await api<FurnitureView>(
        `/api/furniture/${item.id}/actions/${action}`,
        {
          method: "POST",
          body: JSON.stringify({
            expected_status: item.status,
            reason,
            ...extra,
          }),
        },
      );

      setFurniture((current) =>
        current.map((furnitureItem) =>
          furnitureItem.id === item.id ? updated : furnitureItem,
        ),
      );
      setRejecting(null);
      setOverriding(null);
    } catch (error) {
      console.error(
        "Failed to update furniture status",
        error,
      );

      setFurnitureError(
        error instanceof Error
          ? error.message
          : "Couldn't update the listing.",
      );

      // Someone else changed it first: show the current state.
      if (error instanceof ApiError && error.status === 409) {
        void loadFurniture();
      }
    } finally {
      setPendingFurnitureId(null);
    }
  }

  async function updateSocialWorkerApproval(
    user: UserRow,
    approval: "approved" | "rejected",
  ) {
    try {
      await api(
        `/auth/social-workers/${user.id}/approval`,
        {
          method: "POST",
          body: JSON.stringify({
            approval,
          }),
        },
      );

      setUsers((current) =>
        current.map((item) =>
          item.id === user.id
            ? {
                ...item,
                approval,
              }
            : item,
        ),
      );
    } catch (error) {
      console.error(
        "Failed to update social worker approval",
        error,
      );
    }
  }

  const activeUsers = users.filter(
    (user) => !user.disabled,
  ).length;

  const pendingSocialWorkers = users.filter(
    (user) =>
      user.role === "social_worker" &&
      user.approval === "pending",
  ).length;

  const pendingFurniture = furniture.filter(
    (item) => item.status === "pending_review",
  ).length;

  const conditionIssuesWaiting = furniture.filter(
    (item) => conditionToReview(item).length > 0,
  ).length;

  function signoffFor(item: FurnitureView) {
    return conditionSignoffs[item.id] ?? { accepted: false, note: "" };
  }

  function setSignoff(item: FurnitureView, change: Partial<{ accepted: boolean; note: string }>) {
    setConditionSignoffs((current) => ({
      ...current,
      [item.id]: { ...signoffFor(item), ...change },
    }));
  }

  // Nothing to sign off, or the tick and a note are both given.
  function signoffReady(item: FurnitureView) {
    const signoff = signoffFor(item);
    return conditionToReview(item).length === 0 || (signoff.accepted && signoff.note.trim() !== "");
  }

  function signoffPayload(item: FurnitureView) {
    if (conditionToReview(item).length === 0) return {};
    return { conditionAccepted: true, conditionNote: signoffFor(item).note.trim() };
  }

  const filteredUsers = useMemo(() => {
    const query = userSearch.trim().toLowerCase();

    return users.filter((user) => {
      const matchesQuery =
        !query ||
        user.name.toLowerCase().includes(query) ||
        user.email.toLowerCase().includes(query);

      const matchesRole =
        userRoleFilter === "all" ||
        (userRoleFilter === "unassigned"
          ? !user.role
          : user.role === userRoleFilter);

      return matchesQuery && matchesRole;
    });
  }, [users, userSearch, userRoleFilter]);

  const filteredFurniture = useMemo(() => {
    const query = furnitureSearch.trim().toLowerCase();

    return furniture.filter((item) => {
      const matchesQuery =
        !query ||
        (item.title ?? "").toLowerCase().includes(query) ||
        (item.category ?? "").toLowerCase().includes(query) ||
        (item.subcategory ?? "").toLowerCase().includes(query) ||
        (item.donorId ?? "").toLowerCase().includes(query);

      const matchesStatus =
        furnitureStatusFilter === "all" ||
        (furnitureStatusFilter === "condition_issues"
          ? conditionToReview(item).length > 0
          : item.status === furnitureStatusFilter);

      return matchesQuery && matchesStatus;
    });
  }, [furniture, furnitureSearch, furnitureStatusFilter]);

  return (
    <main className="page">
      <div className="page-heading">
        <div>
          <h1>Admin console.</h1>

          <p>
            Oversee the platform, manage account access,
            approve social workers, and review furniture
            before it goes live.
          </p>
        </div>

        <div className="actions">
          <Link
            className="button secondary"
            to="/furniture"
          >
            Review furniture
          </Link>
        </div>
      </div>

      <div className="grid">
        <Card className="metric">
          <span>Active users</span>
          <strong>{activeUsers}</strong>
          <small>
            Accounts currently enabled on the platform.
          </small>
        </Card>

        <Card className="metric">
          <span>Pending social workers</span>
          <strong>{pendingSocialWorkers}</strong>
          <small>
            Social worker accounts awaiting approval.
          </small>
        </Card>

        <Card className="metric">
          <span>Pending furniture</span>
          <strong>{pendingFurniture}</strong>
          <small>
            Furniture listings flagged for review.
          </small>
        </Card>
      </div>

      <div className="match-tabs">
        <button
          type="button"
          className={tab === "dashboard" ? "button" : "button secondary"}
          onClick={() => setTab("dashboard")}
        >
          Dashboard
        </button>

        <button
          type="button"
          className={tab === "users" ? "button" : "button secondary"}
          onClick={() => setTab("users")}
        >
          Users
        </button>

        <button
          type="button"
          className={tab === "furniture" ? "button" : "button secondary"}
          onClick={() => setTab("furniture")}
        >
          Furniture listings
        </button>

        <button
          type="button"
          className={tab === "form" ? "button" : "button secondary"}
          onClick={() => setTab("form")}
        >
          Form experience
        </button>
      </div>

      {tab === "dashboard" && <PlatformDashboard />}

      {tab === "form" && (
      <Card className="admin-panel admin-panel-fullwidth">
        <div className="admin-panel-header">
          <h2>Form experience</h2>
          <span className="pill">
            Live configuration
          </span>
        </div>

        <p>
          Enable or hide form questions for donors at
          runtime. Changes are stored locally in your
          browser.
        </p>

        <div className="form-toggle-list form-toggle-list-fullwidth">
          {formFields.map((field) => (
            <div
              className="field-toggle"
              key={field}
            >
              <span>{fieldLabels[field]}</span>

              <Button
                type="button"
                className={
                  config[field]
                    ? ""
                    : "secondary"
                }
                onClick={() => toggleField(field)}
              >
                {config[field]
                  ? "Shown"
                  : "Hidden"}
              </Button>
            </div>
          ))}
        </div>
      </Card>
      )}

      {tab === "users" && (
        <Card className="admin-panel admin-panel-fullwidth">
          <div className="admin-panel-header">
            <h2>Users</h2>

            <span className="pill">
              {filteredUsers.length === users.length
                ? `${users.length} total`
                : `${filteredUsers.length} of ${users.length}`}
            </span>
          </div>

          <div className="admin-toolbar">
            <input
              type="search"
              placeholder="Search by name or email"
              value={userSearch}
              onChange={(event) => setUserSearch(event.target.value)}
            />

            <select
              value={userRoleFilter}
              onChange={(event) =>
                setUserRoleFilter(event.target.value as RoleFilter)
              }
            >
              <option value="all">All roles</option>
              <option value="donor">Donor</option>
              <option value="social_worker">Social worker</option>
              <option value="admin">Admin</option>
              <option value="unassigned">Unassigned</option>
            </select>
          </div>

          {usersError && (
            <p className="error-text">
              {usersError}
            </p>
          )}

          {usersLoading ? (
            <p className="muted-text">
              Loading users...
            </p>
          ) : users.length === 0 ? (
            <p className="muted-text">
              No users yet.
            </p>
          ) : filteredUsers.length === 0 ? (
            <p className="muted-text">
              No users match your search or filter.
            </p>
          ) : (
            <table className="admin-table">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Role</th>
                  <th>Approval</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>

              <tbody>
                {filteredUsers.map((user) => (
                  <tr key={user.id}>
                    <td>
                      <strong>
                        {user.name || "Unnamed user"}
                      </strong>

                      <div className="muted-text">
                        {user.email || "No email"}
                      </div>
                    </td>

                    <td>
                      {user.role ?? "Unassigned"}
                    </td>

                    <td>
                      {user.role ===
                      "social_worker" ? (
                        <>
                          <span
                            className={`pill ${
                              user.approval ===
                              "approved"
                                ? "pill-success"
                                : user.approval ===
                                    "rejected"
                                  ? "pill-danger"
                                  : ""
                            }`}
                          >
                            {user.approval ??
                              "pending"}
                          </span>

                          {user.approval !==
                            "approved" && (
                            <div className="actions">
                              <Button
                                type="button"
                                onClick={() =>
                                  updateSocialWorkerApproval(
                                    user,
                                    "approved",
                                  )
                                }
                              >
                                Approve
                              </Button>

                              <Button
                                type="button"
                                className="secondary"
                                onClick={() =>
                                  updateSocialWorkerApproval(
                                    user,
                                    "rejected",
                                  )
                                }
                              >
                                Reject
                              </Button>
                            </div>
                          )}
                        </>
                      ) : (
                        <span className="muted-text">
                          —
                        </span>
                      )}
                    </td>

                    <td>
                      <span
                        className={`pill ${
                          user.disabled
                            ? "pill-danger"
                            : "pill-success"
                        }`}
                      >
                        {user.disabled
                          ? "Banned"
                          : "Active"}
                      </span>
                    </td>

                    <td>
                      <Button
                        type="button"
                        className="secondary"
                        onClick={() =>
                          toggleUserStatus(user)
                        }
                      >
                        {user.disabled
                          ? "Unban user"
                          : "Ban user"}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      )}

      {tab === "furniture" && <AdminReviewQueue />}

      {tab === "furniture" && (
        <Card className="admin-panel admin-panel-fullwidth">
          <div className="admin-panel-header">
            <div>
              <h2>Furniture listings</h2>
              <p className="muted-text">
                Review submitted furniture and manage listing status.
              </p>
            </div>

            <span className="pill">
              {filteredFurniture.length === furniture.length
                ? `${furniture.length} listed`
                : `${filteredFurniture.length} of ${furniture.length}`}
            </span>
          </div>

          <div className="admin-toolbar">
            <input
              type="search"
              placeholder="Search by title, category or owner"
              value={furnitureSearch}
              onChange={(event) => setFurnitureSearch(event.target.value)}
            />

            <select
              value={furnitureStatusFilter}
              onChange={(event) =>
                setFurnitureStatusFilter(
                  event.target.value as FurnitureStatusFilter,
                )
              }
            >
              <option value="all">All statuses</option>
              <option value="condition_issues">
                Condition issues waiting ({conditionIssuesWaiting})
              </option>
              {FURNITURE_STATUSES.map((status) => (
                <option key={status} value={status}>
                  {FURNITURE_STATUS_LABELS[status]}
                </option>
              ))}
            </select>
          </div>

          {furnitureError && (
            <p className="error-text">
              {furnitureError}
            </p>
          )}

          {furnitureLoading ? (
            <p className="muted-text">
              Loading furniture...
            </p>
          ) : furniture.length === 0 ? (
            <div className="empty-state">
              <h3>No furniture yet</h3>
              <p className="muted-text">
                Submitted furniture will appear here.
              </p>
            </div>
          ) : filteredFurniture.length === 0 ? (
            <div className="empty-state">
              <h3>No matches</h3>
              <p className="muted-text">
                No furniture matches your search or filter.
              </p>
            </div>
          ) : (
            <div className="admin-furniture-grid">
              {filteredFurniture.map((item) => (
                <article
                  className="admin-furniture-card"
                  key={item.id}
                >
                  <div className="admin-furniture-card-header">
                    <div>
                      <span className="muted-text">
                        {item.condition ?? "Condition unknown"}
                      </span>

                      <h3>{item.title || "Untitled furniture"}</h3>
                    </div>

                    <span
                      className={`pill ${
                        item.status === "available"
                          ? "pill-success"
                          : item.donorStage === "cancelled"
                            ? "pill-danger"
                            : ""
                      }`}
                    >
                      {FURNITURE_STATUS_LABELS[item.status]}
                    </span>
                  </div>

                  <div className="admin-furniture-meta">
                    <div>
                      <span className="muted-text">
                        Owner
                      </span>

                      <strong>
                        {item.donorId ?? "Unknown"}
                      </strong>
                    </div>

                    <div>
                      <span className="muted-text">
                        Listing ID
                      </span>

                      <strong className="admin-furniture-id">
                        {item.id}
                      </strong>
                    </div>
                  </div>

                  {rejecting?.id === item.id && (
                    <label className="form-field">
                      <span>Why is this listing rejected?</span>
                      <textarea
                        value={rejecting.reason}
                        maxLength={500}
                        onChange={(event) =>
                          setRejecting({
                            id: item.id,
                            reason: event.target.value,
                          })
                        }
                      />
                    </label>
                  )}

                  {item.allowedActions.includes("approve") &&
                    (item.photos?.length ?? 0) > 0 && (
                      <label className="form-field">
                        <span>Does the photo show a {item.category ?? "listed item"}?</span>
                        <select
                          value={
                            photoMatches[item.id] === undefined ? "" : photoMatches[item.id] ? "yes" : "no"
                          }
                          onChange={(event) => {
                            const value = event.target.value;
                            setPhotoMatches((current) => {
                              const next = { ...current };
                              if (value === "") delete next[item.id];
                              else next[item.id] = value === "yes";
                              return next;
                            });
                          }}
                        >
                          <option value="">Choose one</option>
                          <option value="yes">Yes</option>
                          <option value="no">No, it shows something else (social workers will be asked to check)</option>
                        </select>
                      </label>
                    )}

                  {conditionToReview(item).length > 0 &&
                    (item.allowedActions.includes("approve") ||
                      item.allowedActions.includes("review_condition")) && (
                      <fieldset className="form-field condition-review-box">
                        <legend>Condition issue to review</legend>
                        <p>
                          The donor reported: {conditionToReview(item).join(", ")}. Social
                          workers cannot request it until you sign off.
                        </p>
                        <ReportedIssue item={item} />
                        <label>
                          <input
                            type="checkbox"
                            checked={signoffFor(item).accepted}
                            onChange={(event) => setSignoff(item, { accepted: event.target.checked })}
                          />{" "}
                          I have reviewed this issue
                        </label>
                        <label className="form-field">
                          <span>Your note (shown to social workers)</span>
                          <textarea
                            value={signoffFor(item).note}
                            maxLength={CONDITION_NOTE_MAX}
                            placeholder="For example: odour aired out per donor; acceptable"
                            onChange={(event) => setSignoff(item, { note: event.target.value })}
                          />
                        </label>
                      </fieldset>
                    )}

                  <div className="admin-furniture-actions">
                    {/* Buttons come from the server's allowedActions. */}
                    {item.allowedActions.includes("approve") && (
                      <Button
                        type="button"
                        disabled={
                          pendingFurnitureId === item.id ||
                          !signoffReady(item) ||
                          ((item.photos?.length ?? 0) > 0 &&
                            photoMatches[item.id] === undefined)
                        }
                        onClick={() =>
                          runFurnitureAction(item, "approve", undefined, {
                            ...((item.photos?.length ?? 0) > 0
                              ? { photoMatchesCategory: photoMatches[item.id] }
                              : {}),
                            ...signoffPayload(item),
                          })
                        }
                      >
                        Approve listing
                      </Button>
                    )}

                    {item.allowedActions.includes("review_condition") && (
                      <Button
                        type="button"
                        disabled={pendingFurnitureId === item.id || !signoffReady(item)}
                        onClick={() =>
                          runFurnitureAction(item, "review_condition", undefined, signoffPayload(item))
                        }
                      >
                        Sign off condition
                      </Button>
                    )}

                    {item.allowedActions.includes("reject") &&
                      (rejecting?.id === item.id ? (
                        <>
                          <Button
                            type="button"
                            className="secondary"
                            disabled={
                              !rejecting.reason.trim() ||
                              pendingFurnitureId === item.id
                            }
                            onClick={() =>
                              runFurnitureAction(
                                item,
                                "reject",
                                rejecting.reason.trim(),
                              )
                            }
                          >
                            Confirm reject
                          </Button>
                          <Button
                            type="button"
                            className="secondary"
                            onClick={() => setRejecting(null)}
                          >
                            Keep
                          </Button>
                        </>
                      ) : (
                        <Button
                          type="button"
                          className="secondary"
                          onClick={() =>
                            setRejecting({ id: item.id, reason: "" })
                          }
                        >
                          Reject
                        </Button>
                      ))}

                    {OVERRIDE_ACTIONS.filter((action) =>
                      item.allowedActions.includes(action),
                    ).map((action) =>
                      overriding?.id === item.id && overriding.action === action ? (
                        <span key={action} className="admin-override">
                          <input
                            value={overriding.reason}
                            maxLength={500}
                            placeholder="Reason (shown to the donor)"
                            onChange={(event) =>
                              setOverriding({ ...overriding, reason: event.target.value })
                            }
                          />
                          <Button
                            type="button"
                            className="secondary"
                            disabled={!overriding.reason.trim() || pendingFurnitureId === item.id}
                            onClick={() =>
                              runFurnitureAction(item, action, overriding.reason.trim())
                            }
                          >
                            Confirm
                          </Button>
                          <Button type="button" className="secondary" onClick={() => setOverriding(null)}>
                            Keep
                          </Button>
                        </span>
                      ) : (
                        <Button
                          key={action}
                          type="button"
                          className="secondary"
                          onClick={() => setOverriding({ id: item.id, action, reason: "" })}
                        >
                          {OVERRIDE_LABELS[action]}
                        </Button>
                      ),
                    )}

                    {item.allowedActions.includes("flag_for_review") && (
                      <Button
                        type="button"
                        className="secondary"
                        disabled={pendingFurnitureId === item.id}
                        onClick={() =>
                          runFurnitureAction(item, "flag_for_review")
                        }
                      >
                        Flag for review
                      </Button>
                    )}

                    <Link
                      className="button secondary"
                      to={`/furniture/${item.id}`}
                    >
                      View listing
                    </Link>
                  </div>
                </article>
              ))}
            </div>
          )}
        </Card>
      )}
    </main>
  );
}