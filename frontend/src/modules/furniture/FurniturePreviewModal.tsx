// The individual furniture page as the donor will see it once submitted (PRD
// EPIC 1 Annex B): photo, item header and sub-header, status, match details and
// the details table, with a dash for any blank answer. The donor form shows it
// live beside the form, or as its own view on a phone ("See preview"), and the
// donor's furniture page uses the same table.

import { useFormConfig } from "../../app/FormConfigContext";
import { CONDITION_ISSUE_FALLBACK } from "../../common/donationSpec";
import {
  annexDetails,
  itemHeader,
  itemSubHeader,
  type HeaderItem,
} from "../../common/furnitureHeader";

export function AnnexDetailsTable({ item }: { item: HeaderItem }) {
  const { conditionIssues } = useFormConfig();
  const labels = new Map(
    (conditionIssues.length ? conditionIssues : CONDITION_ISSUE_FALLBACK).map((issue) => [issue.value, issue.label]),
  );
  return (
    <table className="annex-details">
      <tbody>
        {annexDetails(item, labels).map((row) => (
          <tr key={row.label}>
            <th scope="row">{row.label}</th>
            <td>{row.value}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function FurniturePreview({
  item,
  photoUrl,
  photoCount,
}: {
  item: HeaderItem;
  photoUrl?: string;
  photoCount?: number;
}) {
  return (
    <article className="furniture-preview">
      {photoUrl ? (
        <img className="furniture-preview-photo" src={photoUrl} alt="" />
      ) : (
        <div className="furniture-preview-photo empty">No photo yet</div>
      )}
      {photoCount !== undefined && <p className="field-hint">{photoCount} photo{photoCount === 1 ? "" : "s"}</p>}
      <h2>{itemHeader(item)}</h2>
      <p className="furniture-preview-sub">{itemSubHeader(item) || "—"}</p>
      <dl className="furniture-preview-status">
        <div>
          <dt>Status</dt>
          <dd>Submitted</dd>
        </div>
        <div>
          <dt>Match details</dt>
          <dd>We are looking for a match. Stay tuned!</dd>
        </div>
      </dl>
      <AnnexDetailsTable item={item} />
    </article>
  );
}
