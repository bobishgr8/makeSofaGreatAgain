import {
  createContext,
  ReactNode,
  useContext,
  useEffect,
  useState,
} from "react";

import { api } from "../common/api";
import type { Draft } from "../common/dto/DraftDTO";
import {
  defaultCategoryLabels,
  defaultInitialDraft,
  defaultNeighbourhoods,
  type CategoryLabels,
} from "../common/config";
import { CONDITION_OPTIONS } from "../common/donationSpec";

// The donor form fields an admin can show or hide (backend/app/config.py
// FORM_FIELD_KEYS). Every Annex A question (PRD EPIC 1) is always shown; these
// are the extras the matcher uses, kept switchable as before.
type FormFieldKey =
  | "category" | "subcategory" | "title" | "condition" | "conditionNotes" | "quantity"
  | "widthCm" | "depthCm" | "heightCm" | "neighbourhood" | "floor" | "hasLift" | "fitsInLift"
  | "disassembly" | "delivery" | "deadlineType" | "collectionDeadline" | "availability"
  | "contactName" | "whatsapp" | "safeToUse" | "offeredFree" | "petHousehold"
  | "smokingHousehold" | "contactConsent" | "photos";

export type FormConfig = Record<FormFieldKey, boolean>;

const defaultFormConfig: FormConfig = {
  category: true,
  subcategory: true,
  title: true,
  condition: true,
  conditionNotes: true,
  quantity: true,
  widthCm: true,
  depthCm: true,
  heightCm: true,
  neighbourhood: true,
  floor: true,
  hasLift: true,
  fitsInLift: true,
  disassembly: true,
  delivery: true,
  deadlineType: true,
  collectionDeadline: true,
  availability: true,
  contactName: true,
  whatsapp: true,
  safeToUse: true,
  offeredFree: true,
  petHousehold: true,
  smokingHousehold: true,
  contactConsent: true,
  photos: true,
};

// Indicative delivery prices (backend/app/config.py LOGISTICS_ESTIMATES).
export type LogisticsEstimate = {
  provider: string;
  priceRange: string;
  timing: string;
};

// The condition ticks asked of every item (backend/app/rules.py
// CONDITION_ISSUES, PRD Annex A 5b). "minor" passes with a note on the card;
// "review" needs an admin to sign off before anyone can request it;
// "soft_review" is a review on a bed, sofa or chair and minor otherwise.
export type ConditionIssueOption = {
  value: string;
  label: string;
  short: string;
  kind: "minor" | "review" | "soft_review";
};
export type Option = { value: string; label: string };
// The condition scale (backend/app/scoring.py CONDITIONS).
export type ConditionOption = { value: string; label: string; definition: string };

type ServerFormConfig = {
  categoryLabels?: CategoryLabels;
  neighbourhoods?: string[];
  initialDraft?: Draft;
  formFields?: Partial<FormConfig>;
  logisticsEstimates?: LogisticsEstimate[];
  helpWhatsapp?: string;
  botWhatsapp?: string;
  conditionIssues?: ConditionIssueOption[];
  conditionIssueTextMax?: number;
  conditionOptions?: ConditionOption[];
  pestTreatment?: Option[];
};

type FormConfigContextValue = {
  // Platform-wide donor form field visibility. Stored server-side
  // (backend/app/config.py, Firestore `platformConfig/formFields`) since it
  // is meant to apply to every donor, not just the admin's own browser.
  // Reading it is open to anyone; only admins can write via setField/toggleField.
  config: FormConfig;
  setField: (key: FormFieldKey, value: boolean) => Promise<void>;
  toggleField: (key: FormFieldKey) => Promise<void>;
  categoryLabels: CategoryLabels;
  neighbourhoods: string[];
  initialDraft: Draft;
  logisticsEstimates: LogisticsEstimate[];
  // The team's WhatsApp number for the Help page; "" when not configured.
  helpWhatsapp: string;
  // The bot's number for the landing page's WhatsApp buttons (PRD EPIC 10a).
  botWhatsapp: string;
  conditionIssues: ConditionIssueOption[];
  conditionIssueTextMax: number;
  conditionOptions: ConditionOption[];
  pestTreatment: Option[];
  configLoading: boolean;
};

const FormConfigContext = createContext<FormConfigContextValue | null>(null);

export function FormConfigProvider({ children }: { children: ReactNode }) {
  const [config, setConfig] = useState<FormConfig>(defaultFormConfig);
  const [categoryLabels, setCategoryLabels] = useState<CategoryLabels>(
    defaultCategoryLabels,
  );
  const [neighbourhoods, setNeighbourhoods] = useState<string[]>(
    defaultNeighbourhoods,
  );
  const [initialDraft, setInitialDraft] = useState<Draft>(
    defaultInitialDraft(),
  );
  const [logisticsEstimates, setLogisticsEstimates] = useState<LogisticsEstimate[]>([]);
  const [helpWhatsapp, setHelpWhatsapp] = useState("");
  const [botWhatsapp, setBotWhatsapp] = useState("");
  const [conditionIssues, setConditionIssues] = useState<ConditionIssueOption[]>([]);
  const [conditionIssueTextMax, setConditionIssueTextMax] = useState(300);
  // The built-in copy until the server's arrives (common/donationSpec.ts).
  const [conditionOptions, setConditionOptions] = useState<ConditionOption[]>([...CONDITION_OPTIONS]);
  const [pestTreatment, setPestTreatment] = useState<Option[]>([]);
  const [configLoading, setConfigLoading] = useState(true);

  useEffect(() => {
    let mounted = true;

    api<ServerFormConfig>("/api/config")
      .then((data) => {
        if (!mounted) return;
        if (data.helpWhatsapp) setHelpWhatsapp(data.helpWhatsapp);
        if (data.botWhatsapp) setBotWhatsapp(data.botWhatsapp);
        if (data.conditionIssues) setConditionIssues(data.conditionIssues);
        if (data.conditionIssueTextMax) setConditionIssueTextMax(data.conditionIssueTextMax);
        if (data.conditionOptions?.length) setConditionOptions(data.conditionOptions);
        if (data.pestTreatment) setPestTreatment(data.pestTreatment);
        if (data.categoryLabels) setCategoryLabels(data.categoryLabels);
        if (data.neighbourhoods) setNeighbourhoods(data.neighbourhoods);
        if (data.initialDraft) setInitialDraft(data.initialDraft);
        if (data.logisticsEstimates) setLogisticsEstimates(data.logisticsEstimates);
        if (data.formFields) {
          setConfig((current) => ({ ...current, ...data.formFields }));
        }
      })
      .catch(() => {
        // Keep defaults if the server config can't be loaded.
      })
      .finally(() => {
        if (mounted) setConfigLoading(false);
      });

    return () => {
      mounted = false;
    };
  }, []);

  async function setField(key: FormFieldKey, value: boolean) {
    const previous = config[key];
    setConfig((current) => ({ ...current, [key]: value }));

    try {
      const updated = await api<FormConfig>("/api/config/form-fields", {
        method: "PATCH",
        body: JSON.stringify({ [key]: value }),
      });
      setConfig((current) => ({ ...current, ...updated }));
    } catch (err) {
      console.error("Failed to update form field visibility:", err);
      setConfig((current) => ({ ...current, [key]: previous }));
    }
  }

  function toggleField(key: FormFieldKey) {
    return setField(key, !config[key]);
  }

  return (
    <FormConfigContext.Provider
      value={{
        config,
        setField,
        toggleField,
        categoryLabels,
        neighbourhoods,
        initialDraft,
        logisticsEstimates,
        helpWhatsapp,
        botWhatsapp,
        conditionIssues,
        conditionIssueTextMax,
        conditionOptions,
        pestTreatment,
        configLoading,
      }}
    >
      {children}
    </FormConfigContext.Provider>
  );
}

export function useFormConfig() {
  const context = useContext(FormConfigContext);
  if (!context)
    throw new Error("useFormConfig must be used inside FormConfigProvider");
  return context;
}
