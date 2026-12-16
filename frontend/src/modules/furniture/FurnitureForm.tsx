// The donor form (PRD EPIC 1, Annex A): eight steps with a progress bar, Save
// draft, Submit, and a preview of the individual furniture page (Annex B) —
// live beside the form on a wide screen, a separate view on a phone.
//
// Also the edit page: /donate?draft=<id> continues a draft, and
// /donor/furniture/<id>/edit edits a submitted donation (the category stays).
//
// Mirrors backend/app/validation.py: the backend is the real gate, these checks
// give the donor an immediate, specific message.

import { ChangeEvent, useEffect, useMemo, useState } from "react";
import { getDownloadURL, ref, uploadBytes } from "firebase/storage";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";

import Button from "../../common/components/Button";
import FormField from "../../common/components/FormField";
import MultiSelectDropdown from "../../common/components/MultiSelectDropdown";
import SelectField, { YES_NO_OPTIONS } from "../../common/components/SelectField";
import { api } from "../../common/api";
import { auth, storage } from "../../common/firebase";
import { prepareForUpload } from "../../common/images";
import { useFormConfig } from "../../app/FormConfigContext";
import { addDays, todaySgt } from "../../common/dates";
import {
  ConditionIssueFields,
  hasTickedIssue,
  issueAnswersError,
  issueDetails,
  type IssueAnswers,
} from "../../common/conditionIssues";
import {
  applicableDetails,
  BRAND_MAX,
  CONDITION_FOOTNOTE,
  MAX_PHOTOS,
  ENVIRONMENT_CATEGORIES,
  MIN_COLLECTION_DAYS,
  MIN_PHOTOS,
  missingDetail,
  NOT_COLLECTED_ITEMS,
  OTHER_TEXT_MAX,
  OTHER_TYPE_MAX,
  OTHERS,
  photoSlotsFor,
  questionsFor,
  specFor,
  type Details,
  type Question,
} from "../../common/donationSpec";
import { defaultInitialDraft } from "../../common/config";
import type { Draft } from "../../common/dto/DraftDTO";
import type { FurnitureView } from "../../common/dto/FurnitureDTO";
import FurniturePreview from "./FurniturePreviewModal";
import "./FurnitureForm.css";

// One photo in a slot: picked on this device (file) or already uploaded (url).
type PhotoEntry = { id: string; slot: string; preview: string; file?: File; url?: string };

const MIN_DIMENSION_CM = 1;
const MAX_DIMENSION_CM = 500;
const MIN_FLOOR = 0;
const MAX_FLOOR = 150;
const MAX_DESCRIPTION_LENGTH = 1000;
const MIN_CONDITION_NOTES_LENGTH = 5;
const MAX_CONDITION_NOTES_LENGTH = 800;
const MAX_CONTACT_NAME_LENGTH = 80;
const WHATSAPP_PATTERN = /^\+?[0-9()\-\s]{7,20}$/;
const POSTAL_CODE_PATTERN = /^\d{6}$/;
const NOT_SURE = "Not sure";
const OTHER_CATEGORY = "other";
const MAX_CATEGORIES = 4;

const STEPS = [
  "Start here",
  "About item",
  "Dimensions",
  "Usage period",
  "Condition",
  "Photos",
  "Item-specific",
  "Collection details",
] as const;

const YEAR_OPTIONS = Array.from({ length: 31 }, (_, years) => ({
  value: String(years),
  label: `${years} year${years === 1 ? "" : "s"}`,
}));
const MONTH_OPTIONS = Array.from({ length: 12 }, (_, months) => ({
  value: String(months),
  label: `${months} month${months === 1 ? "" : "s"}`,
}));
const MEASURED_OPTIONS = [
  { value: "exact", label: "Measured with a tape" },
  { value: "approximate", label: "Estimated / approximate" },
];
const FITS_IN_LIFT_OPTIONS = [
  { value: "yes", label: "Yes" },
  { value: "no", label: "No" },
  { value: "not_sure", label: "Not sure" },
];
const DISASSEMBLY_OPTIONS = [
  { value: "not_sure", label: "Not sure" },
  { value: "already", label: "Already dismantled" },
  { value: "yes", label: "Yes" },
  { value: "no", label: "No" },
];
const DELIVERY_OPTIONS = [
  { value: "network", label: "Yes, across our network" },
  { value: "local", label: "Yes, near my area" },
  { value: "maybe", label: "Possibly—contact me" },
  { value: "no", label: "No, collection only" },
];
const AVAILABLE_FROM_OPTIONS = [
  { value: "now", label: "Any time now" },
  { value: "date", label: "From a later date" },
  { value: "not_sure", label: "Not sure yet" },
];
const DEADLINE_OPTIONS = [
  { value: "flexible", label: "Flexible" },
  { value: "specific", label: "Specific date" },
];
const COLLECTION_TIMES = ["Weekday daytime", "Weekday evening", "Saturday", "Sunday", "Flexible"];
const DIMENSION_HINTS: Record<string, string> = {
  bed: "Width across the bed, length from head to foot, height to the top of the headboard.",
  sofa: "Width from arm to arm, depth from front to back, height to the top of the backrest.",
  table: "Width and length of the tabletop, height from the floor to the top.",
  chair: "Width of the seat, depth from front to back, height to the top of the backrest.",
};

function isValidNumber(value: string) {
  return value.trim() !== "" && Number.isFinite(Number(value));
}

function textValue(value: string | string[] | undefined) {
  return typeof value === "string" ? value : "";
}

function listValue(value: string | string[] | undefined) {
  return Array.isArray(value) ? value : value ? [value] : [];
}

// The answer the server's disassembly checks read (collection.disassembly),
// from a category's own "Will it be disassembled" question (Annex A 7).
function disassemblyFromDetails(answer: string | string[] | undefined): string | null {
  if (typeof answer !== "string" || !answer) return null;
  return answer.startsWith("Yes") || answer.includes("disassembly services") ? "yes" : "no";
}

export default function FurnitureForm() {
  const { config, categoryLabels, neighbourhoods, initialDraft, conditionIssueTextMax, conditionOptions } =
    useFormConfig();
  const params = useParams<{ id: string }>();
  const [searchParams] = useSearchParams();
  const editId = params.id ?? searchParams.get("draft") ?? null;
  const navigate = useNavigate();

  const [step, setStep] = useState(0);
  const [draft, setDraft] = useState<Draft>(() => ({
    // Client defaults first, so fields an older server config lacks still exist.
    ...defaultInitialDraft(),
    ...initialDraft,
    contactName: auth.currentUser?.displayName ?? "",
  }));
  const [photos, setPhotos] = useState<PhotoEntry[]>([]);
  // The saved item: a draft being continued, or a submitted donation being edited.
  const [saved, setSaved] = useState<FurnitureView | null>(null);
  const [loading, setLoading] = useState(Boolean(editId));
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState<"" | "draft" | "submit">("");
  const [showPreview, setShowPreview] = useState(false);
  const isDraft = !saved || saved.status === "draft";

  // Fill in what the donor's profile already knows, without overwriting typing.
  useEffect(() => {
    api<{ displayName?: string; phone?: string; address?: string }>("/api/donors/me")
      .then((profile) =>
        setDraft((current) => ({
          ...current,
          contactName: current.contactName || profile.displayName || "",
          whatsapp: current.whatsapp || profile.phone || "",
          pickupAddress: current.pickupAddress || profile.address || "",
        })),
      )
      .catch(() => {});
  }, []);

  // Continue a draft, or edit a submitted donation.
  useEffect(() => {
    if (!editId) return;
    api<FurnitureView>(`/api/furniture/${editId}`)
      .then((item) => {
        setSaved(item);
        setDraft((current) => ({ ...current, ...draftFromItem(item) }));
        setPhotos(
          (item.photos ?? []).map((photo, index) => ({
            id: crypto.randomUUID(),
            slot: photo.slot ?? (index === 0 ? "front" : "additional"),
            preview: photo.url,
            url: photo.url,
          })),
        );
      })
      .catch(() => setError("We could not load this donation."))
      .finally(() => setLoading(false));
  }, [editId]);

  function update<K extends keyof Draft>(key: K, value: Draft[K]) {
    setDraft((current) => ({ ...current, [key]: value }));
  }

  function updateDetail(key: string, value: string | string[]) {
    setDraft((current) => ({ ...current, details: { ...current.details, [key]: value } }));
  }

  const categories = draft.categories.filter((category) => category !== OTHER_CATEGORY);
  const mainCategory = categories[0] ?? "";
  const choseOthers = draft.categories.includes(OTHER_CATEGORY);
  const asksEnvironment = categories.some((category) => ENVIRONMENT_CATEGORIES.includes(category));
  const asksPets = config.petHousehold && asksEnvironment;
  const asksSmoking = config.smokingHousehold && asksEnvironment;

  // The item type for each category, with "Others" replaced by the donor's words.
  const itemTypes = useMemo(() => {
    const types: Record<string, string> = {};
    for (const category of categories) {
      const chosen = draft.subcategories[category] ?? "";
      types[category] = chosen === OTHERS ? (draft.subcategoryOther[category] ?? "").trim() : chosen;
      if (!specFor(category).itemTypes && category === "standing_fan") types[category] = "Standing fan";
    }
    return types;
  }, [categories, draft.subcategories, draft.subcategoryOther]);

  const details = draft.details as Details;
  const questions = questionsFor(categories, details, draft.subcategories);
  const slots = photoSlotsFor(categories, draft.subcategories);
  const brandRequired = categories.some((category) => specFor(category).brandRequired);
  const asksDisassembly = questions.some((question) => question.key === "disassembly");

  const issueAnswers: IssueAnswers = {
    types: listValue(details.conditionIssues),
    text: "",
    treatment: textValue(details.pestTreatment),
    treatedOn: textValue(details.pestTreatedOn),
  };

  function setIssueAnswers(answers: IssueAnswers) {
    setDraft((current) => {
      const next = { ...current.details };
      delete next.pestTreatment;
      delete next.pestTreatedOn;
      return { ...current, details: { ...next, ...issueDetails(answers, false) } };
    });
  }

  function chooseCategories(chosen: string[]) {
    setDraft((current) => {
      // Keep the donor's order: the first chosen is the main category.
      const kept = current.categories.filter((category) => chosen.includes(category));
      const added = chosen.filter((category) => !kept.includes(category));
      return { ...current, categories: [...kept, ...added] };
    });
  }

  // ---------- Photos ----------

  function addPhotos(slot: string, event: ChangeEvent<HTMLInputElement>) {
    setError("");
    const files = Array.from(event.target.files ?? []);
    event.target.value = "";
    if (!files.length) return;
    // Any size is fine: prepareForUpload shrinks each photo to 1600 px before upload.
    const invalid = files.find((file) => !file.type.startsWith("image/"));
    if (invalid) return setError("Each photo must be an image.");
    setPhotos((current) => {
      // A named slot holds one photo (a new one replaces it); "Additional" holds several.
      const replaced = slot === "additional" ? current : current.filter((photo) => photo.slot !== slot);
      const added = (slot === "additional" ? files : files.slice(0, 1)).map((file) => ({
        id: crypto.randomUUID(),
        slot,
        file,
        preview: URL.createObjectURL(file),
      }));
      if (replaced.length + added.length > MAX_PHOTOS) {
        setError(`You can add up to ${MAX_PHOTOS} photos.`);
        return current;
      }
      return [...replaced, ...added];
    });
  }

  function removePhoto(id: string) {
    setPhotos((current) => {
      const removed = current.find((photo) => photo.id === id);
      if (removed?.file) URL.revokeObjectURL(removed.preview);
      return current.filter((photo) => photo.id !== id);
    });
  }

  // Photos in slot order, the first slot's photo first (the one shown on cards).
  const orderedPhotos = useMemo(() => {
    const order = new Map(slots.map((slot, index) => [slot.key, index]));
    return [...photos].sort((a, b) => (order.get(a.slot) ?? 99) - (order.get(b.slot) ?? 99));
  }, [photos, slots]);

  // ---------- Checks, one step at a time ----------

  function checkStep(index: number): string {
    switch (STEPS[index]) {
      case "Start here":
        if (choseOthers) return "We are not collecting other items yet.";
        if (!categories.length) return "Choose what you would like to donate.";
        return "";
      case "About item": {
        for (const category of categories) {
          const spec = specFor(category);
          if (!spec.itemTypes) continue;
          const label = categoryLabels[category] ?? category;
          if (!draft.subcategories[category]) return `Choose the item type for the ${label}.`;
          if (draft.subcategories[category] === OTHERS && !(draft.subcategoryOther[category] ?? "").trim())
            return `Describe the ${label} item type.`;
        }
        if (!draft.description.trim()) return "Tell us a little about the item.";
        if (draft.description.length > MAX_DESCRIPTION_LENGTH)
          return `The description must be at most ${MAX_DESCRIPTION_LENGTH} characters.`;
        if (brandRequired && !draft.brand.trim()) return "Brand is required for this item.";
        if (draft.brand.trim().length > BRAND_MAX || draft.modelNumber.trim().length > BRAND_MAX)
          return `Brand and model number must be at most ${BRAND_MAX} characters.`;
        return "";
      }
      case "Dimensions": {
        if (!config.widthCm) return "";
        const given = [draft.widthCm, draft.lengthCm, draft.depthCm, draft.heightCm].filter((v) => v.trim());
        if (!draft.widthCm.trim() || !draft.heightCm.trim() || !(draft.depthCm.trim() || draft.lengthCm.trim()))
          return "Enter the width, height and the length or depth.";
        if (given.some((value) => !isValidNumber(value) || Number(value) < MIN_DIMENSION_CM || Number(value) > MAX_DIMENSION_CM))
          return `Each measurement must be between ${MIN_DIMENSION_CM} and ${MAX_DIMENSION_CM} cm.`;
        if (!draft.dimensionsApproximate) return "Tell us whether the measurements are exact or approximate.";
        return "";
      }
      case "Usage period":
        if (draft.usageYears === "" || draft.usageMonths === "")
          return "Tell us how long you have been using this item (years and months).";
        return "";
      case "Condition": {
        if (!draft.condition) return "Choose the overall condition.";
        const issueError = issueAnswersError(issueAnswers, conditionIssueTextMax, false);
        if (issueError) return issueError;
        if (hasTickedIssue(issueAnswers.types) && draft.conditionNotes.trim().length < MIN_CONDITION_NOTES_LENGTH)
          return "Please tell us more about the condition issues you ticked.";
        if (draft.conditionNotes.length > MAX_CONDITION_NOTES_LENGTH)
          return `The condition remarks must be at most ${MAX_CONDITION_NOTES_LENGTH} characters.`;
        return "";
      }
      case "Photos": {
        if (!config.photos) return "";
        const missing = slots.find((slot) => !slot.optional && !photos.some((photo) => photo.slot === slot.key));
        if (missing) return `Add a photo: ${missing.label}.`;
        if (photos.length < MIN_PHOTOS) return `Add at least ${MIN_PHOTOS} photos (you have ${photos.length}).`;
        if (photos.length > MAX_PHOTOS) return `You can add up to ${MAX_PHOTOS} photos.`;
        return "";
      }
      case "Item-specific": {
        const unanswered = missingDetail(categories, details, draft.subcategories);
        if (unanswered) return `Please answer: ${unanswered}`;
        const badNumber = questions.find((question) => {
          const value = textValue(details[question.key]).trim();
          if (question.kind !== "number" || !value || value === NOT_SURE) return false;
          const number = Number(value);
          return !Number.isFinite(number) || number < (question.min ?? 0) || (question.max !== undefined && number > question.max);
        });
        if (badNumber)
          return `${badNumber.label} must be between ${badNumber.min ?? 0} and ${badNumber.max ?? "any"}.`;
        if ((asksPets && !draft.petHousehold) || (asksSmoking && !draft.smokingHousehold))
          return "Tell us whether the item has been in a home with pets or smoking.";
        return "";
      }
      case "Collection details": {
        if (config.neighbourhood && !draft.neighbourhood) return "Choose the area to collect from.";
        if (!draft.pickupAddress.trim()) return "Enter the pick-up address.";
        if (!POSTAL_CODE_PATTERN.test(draft.postalCode.replace(/\s/g, "")))
          return "Enter the 6-digit postal code for collection.";
        if (!draft.expectedDeliveryDate) return "Choose when the item needs to be collected.";
        if (draft.expectedDeliveryDate < addDays(todaySgt(), MIN_COLLECTION_DAYS))
          return `We will need at least ${MIN_COLLECTION_DAYS} days to make the delivery.`;
        if (config.floor && !isValidNumber(draft.floor)) return "Enter the floor.";
        if (config.floor && (Number(draft.floor) < MIN_FLOOR || Number(draft.floor) > MAX_FLOOR))
          return `Floor must be between ${MIN_FLOOR} and ${MAX_FLOOR}.`;
        if (config.hasLift && !draft.hasLift) return "Tell us whether there is a lift.";
        if (config.delivery && !draft.delivery) return "Tell us whether you can help deliver.";
        if (config.availability && draft.availability.length === 0) return "Choose your preferred collection times.";
        if (draft.availableFrom === "date") {
          if (!draft.availableFromDate) return "Choose the date the item can be handed over from.";
          if (draft.availableFromDate > draft.expectedDeliveryDate)
            return "The item must be available before its collect-by date.";
        }
        if (config.deadlineType && draft.deadlineType === "specific" && !draft.collectionDeadline)
          return "Choose the collection deadline.";
        if (config.contactName && !draft.contactName.trim()) return "Enter a contact name.";
        if (config.contactName && draft.contactName.trim().length > MAX_CONTACT_NAME_LENGTH)
          return `Contact name must be at most ${MAX_CONTACT_NAME_LENGTH} characters.`;
        if (config.whatsapp && !WHATSAPP_PATTERN.test(draft.whatsapp.trim()))
          return "Enter a valid WhatsApp number, e.g. +65 9123 4567.";
        if ((config.safeToUse && !draft.safeToUse) || (config.offeredFree && !draft.offeredFree) ||
            (config.contactConsent && !draft.contactConsent))
          return "Please confirm the declarations.";
        if (!draft.deliveryCostAcknowledged) return "Please confirm that you'll cover the delivery cost.";
        return "";
      }
      default:
        return "";
    }
  }

  const stepErrors = STEPS.map((_, index) => checkStep(index));
  const firstIncomplete = stepErrors.findIndex(Boolean);
  const complete = firstIncomplete === -1;

  function goTo(index: number) {
    setError("");
    setNotice("");
    setShowPreview(false);
    setStep(index);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function next() {
    if (stepErrors[step]) return setError(stepErrors[step]);
    goTo(Math.min(STEPS.length - 1, step + 1));
  }

  // ---------- Saving ----------

  async function uploadPhotos(): Promise<PhotoEntry[]> {
    const user = auth.currentUser;
    if (!user) throw new Error("Please log in before saving your donation.");
    const uploaded = await Promise.all(
      orderedPhotos.map(async (photo) => {
        if (photo.url) return photo;
        // Re-encoded without metadata: see common/images.ts.
        const cleaned = await prepareForUpload(photo.file as File);
        const storageRef = ref(storage, `furniture/${user.uid}/${crypto.randomUUID()}.jpg`);
        await uploadBytes(storageRef, cleaned, { contentType: "image/jpeg" });
        return { ...photo, url: await getDownloadURL(storageRef) };
      }),
    );
    setPhotos(uploaded);
    return uploaded;
  }

  function payload(uploaded: PhotoEntry[]) {
    const numberOr = (value: string) => (isValidNumber(value) ? Number(value) : undefined);
    const itemDetails: Details = {
      ...applicableDetails(categories, details, draft.subcategories),
      ...(details.conditionIssues ? issueDetails(issueAnswers, false) : {}),
    };
    const chairs = Number(textValue(details.numberOfChairs));
    const disassembly = disassemblyFromDetails(details.disassembly);
    const body: Record<string, unknown> = {
      category: mainCategory,
      categories,
      subcategory: itemTypes[mainCategory] || null,
      subcategories: itemTypes,
      description: draft.description.trim(),
      brand: draft.brand.trim() || null,
      modelNumber: draft.modelNumber.trim() || null,
      details: itemDetails,
      condition: draft.condition || undefined,
      conditionNotes: draft.conditionNotes.trim(),
      usage:
        draft.usageYears !== "" || draft.usageMonths !== ""
          ? { years: Number(draft.usageYears || 0), months: Number(draft.usageMonths || 0) }
          : undefined,
      quantity: mainCategory === "chair" && chairs >= 1 && chairs <= 20 ? chairs : 1,
      dimensionsCm: {
        width: numberOr(draft.widthCm),
        length: numberOr(draft.lengthCm),
        depth: numberOr(draft.depthCm),
        height: numberOr(draft.heightCm),
      },
      dimensionsApproximate: draft.dimensionsApproximate ? draft.dimensionsApproximate === "approximate" : null,
      photos: uploaded.map((photo, index) => ({ url: photo.url, isPrimary: index === 0, slot: photo.slot })),
      location: { city: "ReFurbish", district: draft.neighbourhood },
      collection: {
        floor: numberOr(draft.floor),
        hasLift: draft.hasLift ? draft.hasLift === "yes" : undefined,
        fitsInLift: draft.fitsInLift || "not_sure",
        disassembly: disassembly ?? (draft.disassembly || "not_sure"),
        donorCanDeliver: draft.delivery ? draft.delivery !== "no" : undefined,
        deliveryArea: draft.delivery || undefined,
        deadlineType: draft.deadlineType,
        availableUntil: draft.deadlineType === "specific" ? draft.collectionDeadline : null,
        availability: draft.availability,
        availableFrom: draft.availableFrom === "date" ? draft.availableFromDate : draft.availableFrom,
      },
      safety: {
        donorConfirmedSafe: draft.safeToUse,
        offeredFree: draft.offeredFree,
        petHousehold: (asksPets && draft.petHousehold) || null,
        smokingHousehold: (asksSmoking && draft.smokingHousehold) || null,
      },
      expectedDeliveryDate: draft.expectedDeliveryDate || undefined,
      deliveryCostAcknowledged: draft.deliveryCostAcknowledged,
    };
    if (draft.pickupAddress.trim()) body.pickupAddress = draft.pickupAddress.trim();
    if (draft.postalCode.trim()) body.postalCode = draft.postalCode.replace(/\s/g, "");
    return JSON.parse(JSON.stringify(body)) as Record<string, unknown>;
  }

  async function saveProfile() {
    await api("/api/donors/me", {
      method: "PATCH",
      body: JSON.stringify({
        displayName: draft.contactName,
        phone: draft.whatsapp,
        preferredContactMethod: "whatsapp",
        consent: { contactAllowed: draft.contactConsent },
      }),
    });
  }

  // A submitted donation sends only what may still change (lifecycle.EDITABLE_FIELDS).
  function editPayload(body: Record<string, unknown>) {
    const { category: _c, categories: _cs, deliveryCostAcknowledged: _d, ...rest } = body;
    if (saved && rest.expectedDeliveryDate === saved.expectedDeliveryDate) delete rest.expectedDeliveryDate;
    return rest;
  }

  async function saveDraft() {
    if (!mainCategory) return setError("Choose what you would like to donate before saving a draft.");
    setBusy("draft");
    setError("");
    setNotice("");
    try {
      const body = payload(await uploadPhotos());
      let item: FurnitureView;
      if (saved) {
        item = await api<FurnitureView>(`/api/furniture/${saved.id}`, { method: "PATCH", body: JSON.stringify(body) });
      } else {
        item = await api<FurnitureView>("/api/furniture", {
          method: "POST",
          body: JSON.stringify({ ...body, draft: true }),
        });
        window.history.replaceState(null, "", `/donate?draft=${item.id}`);
      }
      setSaved(item);
      setNotice("Draft saved. You can come back to it from Your donations.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "We could not save the draft.");
    } finally {
      setBusy("");
    }
  }

  async function submit() {
    if (!complete) {
      setStep(firstIncomplete);
      return setError(stepErrors[firstIncomplete]);
    }
    setBusy("submit");
    setError("");
    try {
      const body = payload(await uploadPhotos());
      await saveProfile();
      let item: FurnitureView;
      if (!saved) {
        item = await api<FurnitureView>("/api/furniture", { method: "POST", body: JSON.stringify(body) });
      } else if (saved.status === "draft") {
        await api(`/api/furniture/${saved.id}`, { method: "PATCH", body: JSON.stringify(body) });
        item = await api<FurnitureView>(`/api/furniture/${saved.id}/actions/submit`, {
          method: "POST",
          body: JSON.stringify({ expected_status: "draft" }),
        });
      } else {
        item = await api<FurnitureView>(`/api/furniture/${saved.id}`, {
          method: "PATCH",
          body: JSON.stringify(editPayload(body)),
        });
      }
      navigate(`/donor/furniture/${item.id}`);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "We could not submit the donation.");
    } finally {
      setBusy("");
    }
  }

  // ---------- The preview (Annex B) ----------

  const previewItem = {
    title: "",
    category: mainCategory,
    categories,
    subcategory: itemTypes[mainCategory] ?? "",
    brand: draft.brand,
    modelNumber: draft.modelNumber,
    description: draft.description,
    details,
    condition: draft.condition,
    conditionNotes: draft.conditionNotes,
    usage:
      draft.usageYears !== "" || draft.usageMonths !== ""
        ? { years: Number(draft.usageYears || 0), months: Number(draft.usageMonths || 0) }
        : null,
    dimensionsCm: {
      width: Number(draft.widthCm) || undefined,
      length: Number(draft.lengthCm) || undefined,
      depth: Number(draft.depthCm) || undefined,
      height: Number(draft.heightCm) || undefined,
    },
    location: { district: draft.neighbourhood },
    safety: { petHousehold: draft.petHousehold, smokingHousehold: draft.smokingHousehold },
    expectedDeliveryDate: draft.expectedDeliveryDate,
    private: { pickupAddress: draft.pickupAddress, postalCode: draft.postalCode },
  };
  const preview = (
    <FurniturePreview item={previewItem} photoUrl={orderedPhotos[0]?.preview} photoCount={photos.length} />
  );

  if (loading) return <main className="donation-page"><p>Loading your donation…</p></main>;

  if (saved && !["draft", "pending_review", "available"].includes(saved.status)) {
    return (
      <main className="donation-page">
        <h1>This donation can no longer be edited.</h1>
        <p>Once a donation is matched, changes go through the social worker.</p>
      </main>
    );
  }

  // The donor's phone view of the preview, with a way back to the form.
  if (showPreview) {
    return (
      <main className="donation-page preview-only">
        <button type="button" className="back-button" onClick={() => setShowPreview(false)}>
          ← Back to editing
        </button>
        {preview}
      </main>
    );
  }

  return (
    <main className="donation-page">
      <header className="donation-heading">
        <div>
          <p className="donation-kicker">{saved && !isDraft ? "Edit your donation" : "Give an item"}</p>
          <h1>Let it be useful somewhere else.</h1>
          <p>Just the practical things a new household needs to know. No sales pitch required.</p>
        </div>
      </header>

      <nav className="step-tabs" aria-label="Form progress">
        <div className="step-bar" aria-hidden="true">
          <i style={{ width: `${(STEPS.filter((_, index) => !stepErrors[index]).length / STEPS.length) * 100}%` }} />
        </div>
        <ol>
          {STEPS.map((label, index) => (
            <li key={label}>
              <button
                type="button"
                className={`${index === step ? "current" : ""} ${stepErrors[index] ? "" : "done"}`}
                aria-current={index === step ? "step" : undefined}
                onClick={() => goTo(index)}
              >
                <span className="step-mark">{stepErrors[index] ? index + 1 : "✓"}</span>
                {label}
              </button>
            </li>
          ))}
        </ol>
      </nav>

      <div className="donation-layout">
        <form className="donation-form" onSubmit={(event) => event.preventDefault()} noValidate>
          {STEPS[step] === "Start here" && (
            <section>
              <p className="form-kicker">Start here</p>
              <h2>What would you like to donate?</h2>
              <MultiSelectDropdown
                label="Item category (choose more than one if it is, say, a sofa bed)"
                value={draft.categories}
                options={[
                  ...Object.entries(categoryLabels)
                    .filter(([value]) => value !== OTHER_CATEGORY)
                    .map(([value, label]) => ({ value, label: label.charAt(0).toUpperCase() + label.slice(1) })),
                  { value: OTHER_CATEGORY, label: "Others" },
                ]}
                exclusive={OTHER_CATEGORY}
                max={MAX_CATEGORIES}
                onChange={chooseCategories}
              />
              {saved && !isDraft && (
                <p className="field-hint">The category cannot change after submitting. Start a new donation instead.</p>
              )}
              {mainCategory && categories.length > 1 && (
                <p className="field-hint">
                  Main category: {categoryLabels[mainCategory]}. The questions for each category you chose will appear.
                </p>
              )}
              {choseOthers && (
                <div className="privacy-note others-note">
                  <strong>Thank you for your interest!</strong>
                  <p>
                    As we are just starting out, we will only start with the selected furniture categories. Do let us
                    know if there are other items that you would like to donate and we will see how it can work out
                    for our next iteration. Thank you.
                  </p>
                  <p>Items we won&rsquo;t deliver at the moment:</p>
                  <ul>
                    {NOT_COLLECTED_ITEMS.map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                  <p>If you are keen to donate these items, we will refer you to Ko Yang.</p>
                </div>
              )}
            </section>
          )}

          {STEPS[step] === "About item" && (
            <section>
              <p className="form-kicker">About item</p>
              <h2>Tell us a little more about the item</h2>
              <div className="form-grid">
                {categories.map((category) => {
                  const spec = specFor(category);
                  if (!spec.itemTypes) return null;
                  const label = categoryLabels[category] ?? category;
                  return (
                    <div key={category} className="wide form-grid">
                      <SelectField
                        label={`Item type (${label})`}
                        value={draft.subcategories[category] ?? ""}
                        options={spec.itemTypes}
                        onChange={(value) => update("subcategories", { ...draft.subcategories, [category]: value })}
                        required
                      />
                      {draft.subcategories[category] === OTHERS && (
                        <FormField label={`Describe the ${label} type (up to ${OTHER_TYPE_MAX} characters)`}>
                          <input
                            value={draft.subcategoryOther[category] ?? ""}
                            maxLength={OTHER_TYPE_MAX}
                            onChange={(event) =>
                              update("subcategoryOther", { ...draft.subcategoryOther, [category]: event.target.value })
                            }
                            required
                          />
                        </FormField>
                      )}
                    </div>
                  );
                })}
                <div className="wide">
                  <FormField label="Item description">
                    <textarea
                      value={draft.description}
                      maxLength={MAX_DESCRIPTION_LENGTH}
                      placeholder="For example: solid teak, bought in 2021, moving overseas"
                      onChange={(event) => update("description", event.target.value)}
                      required
                    />
                  </FormField>
                </div>
                <FormField label={brandRequired ? "Brand" : "Brand (optional)"}>
                  <input
                    value={draft.brand}
                    maxLength={BRAND_MAX}
                    onChange={(event) => update("brand", event.target.value)}
                    required={brandRequired}
                  />
                </FormField>
                <FormField label="Model number (optional)">
                  <input
                    value={draft.modelNumber}
                    maxLength={BRAND_MAX}
                    onChange={(event) => update("modelNumber", event.target.value)}
                  />
                </FormField>
              </div>
            </section>
          )}

          {STEPS[step] === "Dimensions" && (
            <section>
              <p className="form-kicker">Dimensions</p>
              <h2>What are the dimensions?</h2>
              <p className="field-hint">
                Approximate measurements are okay. {DIMENSION_HINTS[mainCategory] ?? ""}
              </p>
              <div className="form-grid four">
                {(
                  [
                    ["widthCm", "Width (W)"],
                    ["lengthCm", "Length (L)"],
                    ["depthCm", "Depth (D)"],
                    ["heightCm", "Height (H)"],
                  ] as const
                ).map(([key, label]) => (
                  <FormField key={key} label={`${label}, cm`}>
                    <input
                      type="number"
                      min={MIN_DIMENSION_CM}
                      max={MAX_DIMENSION_CM}
                      value={draft[key]}
                      onChange={(event) => update(key, event.target.value)}
                    />
                  </FormField>
                ))}
              </div>
              <SelectField
                label="How were these measured?"
                value={draft.dimensionsApproximate}
                options={MEASURED_OPTIONS}
                onChange={(value) => update("dimensionsApproximate", value as Draft["dimensionsApproximate"])}
                required
              />
            </section>
          )}

          {STEPS[step] === "Usage period" && (
            <section>
              <p className="form-kicker">Usage period</p>
              <h2>How long have you been using this item?</h2>
              <div className="form-grid">
                <SelectField
                  label="Years"
                  value={draft.usageYears}
                  options={YEAR_OPTIONS}
                  onChange={(value) => update("usageYears", value)}
                  required
                />
                <SelectField
                  label="Months"
                  value={draft.usageMonths}
                  options={MONTH_OPTIONS}
                  onChange={(value) => update("usageMonths", value)}
                  required
                />
              </div>
            </section>
          )}

          {STEPS[step] === "Condition" && (
            <section>
              <p className="form-kicker">Condition</p>
              <h2>Overall condition</h2>
              <div className="form-grid">
                <SelectField
                  label="What condition is the item in?"
                  value={draft.condition}
                  options={conditionOptions.map((option) => ({ value: option.value, label: option.label }))}
                  onChange={(value) => update("condition", value)}
                  hint={conditionOptions.find((option) => option.value === draft.condition)?.definition}
                  required
                />
                <ConditionIssueFields value={issueAnswers} onChange={setIssueAnswers} withText={false} />
                <div className="wide">
                  <FormField
                    label={
                      hasTickedIssue(issueAnswers.types)
                        ? "Please elaborate on the issues you ticked"
                        : "Anything else we should know about the condition? (optional)"
                    }
                  >
                    <textarea
                      value={draft.conditionNotes}
                      maxLength={MAX_CONDITION_NOTES_LENGTH}
                      onChange={(event) => update("conditionNotes", event.target.value)}
                    />
                  </FormField>
                </div>
              </div>
              <p className="condition-footnote">{CONDITION_FOOTNOTE}</p>
            </section>
          )}

          {STEPS[step] === "Photos" && (
            <section>
              <p className="form-kicker">Photos</p>
              <h2>Upload photos of the item</h2>
              <p className="field-hint">
                At least {MIN_PHOTOS} and up to {MAX_PHOTOS} photos. You have {photos.length}. The{" "}
                {slots[0]?.label.toLowerCase() ?? "first"} photo is shown on the item card.
              </p>
              <div className="photo-slots">
                {slots.map((slot) => {
                  const inSlot = orderedPhotos.filter((photo) => photo.slot === slot.key);
                  const canAdd = photos.length < MAX_PHOTOS && (slot.key === "additional" || inSlot.length === 0);
                  return (
                    <div className="photo-slot" key={slot.key}>
                      <strong>
                        {slot.label}
                        {slot.optional ? " (optional)" : " *"}
                      </strong>
                      <div className="photo-grid">
                        {inSlot.map((photo) => (
                          <figure key={photo.id}>
                            <img src={photo.preview} alt={slot.label} />
                            {orderedPhotos[0]?.id === photo.id && <figcaption>Shown</figcaption>}
                            <button type="button" onClick={() => removePhoto(photo.id)} aria-label={`Remove ${slot.label}`}>
                              ×
                            </button>
                          </figure>
                        ))}
                        {canAdd && (
                          <label className="photo-add">
                            ＋<span>{inSlot.length ? "Add another" : "Add photo"}</span>
                            <input
                              type="file"
                              accept="image/*"
                              multiple={slot.key === "additional"}
                              onChange={(event) => addPhotos(slot.key, event)}
                            />
                          </label>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {STEPS[step] === "Item-specific" && (
            <section>
              <p className="form-kicker">Item-specific</p>
              <h2>A few questions about this {categoryLabels[mainCategory] ?? "item"}</h2>
              <div className="form-grid">
                {questions.map((question) => (
                  <DetailQuestion
                    key={question.key}
                    question={question}
                    value={details[question.key]}
                    otherValue={question.otherKey ? textValue(details[question.otherKey]) : ""}
                    onChange={(value) => updateDetail(question.key, value)}
                    onOtherChange={(value) => question.otherKey && updateDetail(question.otherKey, value)}
                  />
                ))}
                {asksPets && (
                  <SelectField
                    label="Household environment: pets"
                    value={draft.petHousehold}
                    options={[
                      { value: "no", label: "Pet-free" },
                      { value: "yes", label: "Pets in household" },
                    ]}
                    onChange={(value) => update("petHousehold", value as Draft["petHousehold"])}
                    required
                  />
                )}
                {asksSmoking && (
                  <SelectField
                    label="Household environment: smoking"
                    value={draft.smokingHousehold}
                    options={[
                      { value: "no", label: "Smoke-free" },
                      { value: "yes", label: "Smoking household" },
                    ]}
                    onChange={(value) => update("smokingHousehold", value as Draft["smokingHousehold"])}
                    required
                  />
                )}
              </div>
            </section>
          )}

          {STEPS[step] === "Collection details" && (
            <section>
              <p className="form-kicker">Collection details</p>
              <h2>Where and when should the item be collected?</h2>
              <div className="privacy-note">
                <strong>Your exact address is not published.</strong>
                <p>Only the area is used for matching. Precise handover details are shared after a match.</p>
              </div>
              <div className="form-grid">
                {config.neighbourhood && (
                  <SelectField
                    label="Area"
                    value={draft.neighbourhood}
                    options={neighbourhoods}
                    onChange={(value) => update("neighbourhood", value)}
                    required
                  />
                )}
                <FormField label="Address">
                  <input
                    value={draft.pickupAddress}
                    maxLength={200}
                    placeholder="e.g. 88 Tampines Road"
                    onChange={(event) => update("pickupAddress", event.target.value)}
                    required
                  />
                </FormField>
                <FormField label="Postal code">
                  <input
                    value={draft.postalCode}
                    inputMode="numeric"
                    maxLength={7}
                    placeholder="e.g. 529889"
                    onChange={(event) => update("postalCode", event.target.value)}
                    required
                  />
                </FormField>
                <FormField label="When does the item need to be collected?">
                  <input
                    type="date"
                    value={draft.expectedDeliveryDate}
                    onChange={(event) => update("expectedDeliveryDate", event.target.value)}
                    required
                  />
                  {draft.expectedDeliveryDate &&
                    draft.expectedDeliveryDate < addDays(todaySgt(), MIN_COLLECTION_DAYS) && (
                      <small className="error">We will need at least {MIN_COLLECTION_DAYS} days to make the delivery.</small>
                    )}
                </FormField>
                {config.floor && (
                  <FormField label="Floor">
                    <input
                      type="number"
                      min={MIN_FLOOR}
                      max={MAX_FLOOR}
                      value={draft.floor}
                      onChange={(event) => update("floor", event.target.value)}
                      required
                    />
                  </FormField>
                )}
                {config.hasLift && (
                  <SelectField
                    label="Lift available"
                    value={draft.hasLift}
                    options={YES_NO_OPTIONS}
                    onChange={(value) => update("hasLift", value)}
                    required
                  />
                )}
                {config.fitsInLift && (
                  <SelectField
                    label="Fits inside lift"
                    value={draft.fitsInLift}
                    options={FITS_IN_LIFT_OPTIONS}
                    onChange={(value) => update("fitsInLift", value)}
                  />
                )}
                {config.disassembly && !asksDisassembly && (
                  <SelectField
                    label="Can it be dismantled?"
                    value={draft.disassembly}
                    options={DISASSEMBLY_OPTIONS}
                    onChange={(value) => update("disassembly", value)}
                  />
                )}
                {config.delivery && (
                  <SelectField
                    label="Can you help deliver?"
                    value={draft.delivery}
                    options={DELIVERY_OPTIONS}
                    onChange={(value) => update("delivery", value)}
                    required
                  />
                )}
                <SelectField
                  label="When can the item be handed over?"
                  value={draft.availableFrom}
                  options={AVAILABLE_FROM_OPTIONS}
                  onChange={(value) => update("availableFrom", (value || "now") as Draft["availableFrom"])}
                />
                {draft.availableFrom === "date" && (
                  <FormField label="Available from">
                    <input
                      type="date"
                      value={draft.availableFromDate}
                      onChange={(event) => update("availableFromDate", event.target.value)}
                    />
                  </FormField>
                )}
                {config.deadlineType && (
                  <SelectField
                    label="Collection deadline"
                    value={draft.deadlineType}
                    options={DEADLINE_OPTIONS}
                    onChange={(value) => update("deadlineType", (value || "flexible") as Draft["deadlineType"])}
                  />
                )}
                {config.deadlineType && draft.deadlineType === "specific" && config.collectionDeadline && (
                  <FormField label="Deadline date">
                    <input
                      type="date"
                      value={draft.collectionDeadline}
                      onChange={(event) => update("collectionDeadline", event.target.value)}
                    />
                  </FormField>
                )}
                {config.availability && (
                  <MultiSelectDropdown
                    label="Preferred collection times"
                    value={draft.availability}
                    options={COLLECTION_TIMES}
                    onChange={(value) => update("availability", value)}
                  />
                )}
                {config.contactName && (
                  <FormField label="Contact name">
                    <input
                      value={draft.contactName}
                      onChange={(event) => update("contactName", event.target.value)}
                      maxLength={MAX_CONTACT_NAME_LENGTH}
                      required
                    />
                  </FormField>
                )}
                {config.whatsapp && (
                  <FormField label="WhatsApp number">
                    <input
                      type="tel"
                      value={draft.whatsapp}
                      onChange={(event) => update("whatsapp", event.target.value)}
                      placeholder="+65 9123 4567"
                      required
                    />
                  </FormField>
                )}
              </div>
              <div className="declarations">
                {config.safeToUse && (
                  <label>
                    <input
                      type="checkbox"
                      checked={draft.safeToUse}
                      onChange={(event) => update("safeToUse", event.target.checked)}
                    />{" "}
                    The item is safe and usable as described.
                  </label>
                )}
                {config.offeredFree && (
                  <label>
                    <input
                      type="checkbox"
                      checked={draft.offeredFree}
                      onChange={(event) => update("offeredFree", event.target.checked)}
                    />{" "}
                    The item is offered without charge.
                  </label>
                )}
                {config.contactConsent && (
                  <label>
                    <input
                      type="checkbox"
                      checked={draft.contactConsent}
                      onChange={(event) => update("contactConsent", event.target.checked)}
                    />{" "}
                    I agree to be contacted about collection and handover.
                  </label>
                )}
                <label>
                  <input
                    type="checkbox"
                    checked={draft.deliveryCostAcknowledged}
                    onChange={(event) => update("deliveryCostAcknowledged", event.target.checked)}
                  />{" "}
                  Yes, I understand that I&rsquo;ll need to cover the delivery cost for the item to reach the
                  recipient.
                </label>
              </div>
            </section>
          )}

          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}
          {notice && <p className="form-notice">{notice}</p>}
          <div className="form-actions step-nav">
            {step > 0 && (
              <button type="button" className="back-button" onClick={() => goTo(step - 1)}>
                ← Back
              </button>
            )}
            {step < STEPS.length - 1 && (
              <Button type="button" className="secondary" onClick={next} disabled={choseOthers}>
                Continue →
              </Button>
            )}
          </div>
        </form>

        <aside className="live-preview" aria-label="Preview of your furniture page">
          <p className="form-kicker">Live preview</p>
          {preview}
        </aside>
      </div>

      <div className="form-sticky-bar">
        <Button
          type="button"
          onClick={submit}
          disabled={Boolean(busy) || choseOthers || !complete}
          title={complete ? undefined : stepErrors[firstIncomplete]}
        >
          {busy === "submit" ? "Submitting…" : saved && !isDraft ? "Save changes" : "Submit"}
        </Button>
        {isDraft && (
          <Button type="button" className="secondary" onClick={saveDraft} disabled={Boolean(busy) || choseOthers}>
            {busy === "draft" ? "Saving…" : "Save draft"}
          </Button>
        )}
        <Button type="button" className="secondary see-preview" onClick={() => setShowPreview(true)}>
          See preview
        </Button>
      </div>
    </main>
  );
}

// The form's state from a saved item (a draft being continued, or an edit).
function draftFromItem(item: FurnitureView): Partial<Draft> {
  const categories = item.categories?.length ? item.categories : item.category ? [item.category] : [];
  const types = item.subcategories ?? (item.category && item.subcategory ? { [item.category]: item.subcategory } : {});
  const subcategories: Record<string, string> = {};
  const subcategoryOther: Record<string, string> = {};
  for (const [category, type] of Object.entries(types)) {
    const known = specFor(category).itemTypes;
    if (!known || known.includes(type)) subcategories[category] = type;
    else {
      subcategories[category] = OTHERS;
      subcategoryOther[category] = type;
    }
  }
  const details: Details = {};
  for (const [key, value] of Object.entries(item.details ?? {})) {
    details[key] = Array.isArray(value) ? value : String(value);
  }
  const dims = item.dimensionsCm ?? {};
  const collection = item.collection ?? {};
  const availableFrom = collection.availableFrom;
  const answer = (value: unknown): "" | "yes" | "no" => (value === "yes" || value === true ? "yes" : value === "no" ? "no" : "");
  return {
    categories,
    subcategories,
    subcategoryOther,
    description: item.description ?? "",
    brand: item.brand ?? "",
    modelNumber: item.modelNumber ?? "",
    details,
    condition: item.condition ?? "",
    conditionNotes: item.conditionNotes ?? "",
    usageYears: item.usage ? String(item.usage.years ?? 0) : "",
    usageMonths: item.usage ? String(item.usage.months ?? 0) : "",
    widthCm: dims.width ? String(dims.width) : "",
    lengthCm: dims.length ? String(dims.length) : "",
    depthCm: dims.depth ? String(dims.depth) : "",
    heightCm: dims.height ? String(dims.height) : "",
    dimensionsApproximate:
      item.dimensionsApproximate === true ? "approximate" : item.dimensionsApproximate === false ? "exact" : "",
    neighbourhood: item.location?.district ?? "",
    pickupAddress: item.private?.pickupAddress ?? "",
    postalCode: item.private?.postalCode ?? "",
    expectedDeliveryDate: item.expectedDeliveryDate ?? "",
    floor: collection.floor !== undefined && collection.floor !== null ? String(collection.floor) : "",
    hasLift: collection.hasLift === true ? "yes" : collection.hasLift === false ? "no" : "",
    fitsInLift: collection.fitsInLift ?? "",
    disassembly: collection.disassembly ?? "",
    delivery: collection.deliveryArea ?? "",
    deadlineType: collection.deadlineType === "specific" ? "specific" : "flexible",
    collectionDeadline: collection.availableUntil ?? "",
    availability: collection.availability ?? [],
    availableFrom: availableFrom === "not_sure" ? "not_sure" : availableFrom && availableFrom !== "now" ? "date" : "now",
    availableFromDate: availableFrom && !["now", "not_sure"].includes(availableFrom) ? availableFrom : "",
    safeToUse: Boolean(item.safety?.donorConfirmedSafe),
    offeredFree: Boolean(item.safety?.offeredFree),
    petHousehold: answer(item.safety?.petHousehold),
    smokingHousehold: answer(item.safety?.smokingHousehold),
    deliveryCostAcknowledged: Boolean(item.deliveryCostAcknowledged),
  };
}

function DetailQuestion({
  question,
  value,
  otherValue,
  onChange,
  onOtherChange,
}: {
  question: Question;
  value: string | string[] | undefined;
  otherValue: string;
  onChange: (value: string | string[]) => void;
  onOtherChange: (value: string) => void;
}) {
  const label = question.optional ? `${question.label} (optional)` : question.label;
  const withUnit = question.unit && question.kind !== "choice" ? `${label} (${question.unit})` : label;
  const hasOther = value === OTHERS || (Array.isArray(value) && value.includes(OTHERS));
  const other = question.otherKey && hasOther && (
    <FormField label={`${question.label}: please describe (up to ${OTHER_TEXT_MAX} characters)`}>
      <input value={otherValue} maxLength={OTHER_TEXT_MAX} onChange={(event) => onOtherChange(event.target.value)} />
    </FormField>
  );

  if (question.kind === "choice") {
    return (
      <>
        <SelectField
          label={question.unit ? `${label} (${question.unit})` : label}
          value={textValue(value)}
          options={question.options ?? []}
          onChange={onChange}
          required={!question.optional}
        />
        {other}
      </>
    );
  }
  if (question.kind === "multi") {
    return (
      <>
        <MultiSelectDropdown label={label} value={listValue(value)} options={question.options ?? []} onChange={onChange} />
        {other}
      </>
    );
  }
  if (question.kind === "number") {
    const text = textValue(value);
    const notSure = text === NOT_SURE;
    return (
      <div>
        <FormField label={withUnit}>
          <input
            type="number"
            min={question.min ?? 0}
            max={question.max}
            step="any"
            value={notSure ? "" : text}
            disabled={notSure}
            onChange={(event) => onChange(event.target.value)}
            required={!question.optional && !notSure}
          />
        </FormField>
        {question.allowNotSure && (
          <SelectField
            label="Or"
            value={notSure ? NOT_SURE : ""}
            placeholder="I know the measurement"
            options={[NOT_SURE]}
            onChange={(choice) => onChange(choice === NOT_SURE ? NOT_SURE : "")}
          />
        )}
      </div>
    );
  }
  return (
    <div className="wide">
      <FormField label={label}>
        <textarea value={textValue(value)} maxLength={500} onChange={(event) => onChange(event.target.value)} />
      </FormField>
    </div>
  );
}
