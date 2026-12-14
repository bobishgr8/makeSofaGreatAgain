import { useState } from "react";
import type { SubmitEventHandler } from "react";
import { useNavigate } from "react-router-dom";

import { api } from "../../common/api";
import { useFormConfig } from "../../app/FormConfigContext";

import Button from "../../common/components/Button";
import FormField from "../../common/components/FormField";

// What a need can ask of an item. Mirrors backend/app/cases.py; the matcher
// (backend/app/rules.py) checks each one.
export const SUBTYPES: Record<string, Array<[string, string]>> = {
  washing_machine: [
    ["either", "Any washer or dryer"],
    ["washer", "Washing machine (any)"],
    ["front_load", "Front-load washing machine"],
    ["top_load", "Top-load washing machine"],
    ["dryer", "Dryer"],
  ],
  storage: [
    ["either", "Any"],
    ["wardrobe", "Wardrobe"],
    ["cabinet", "Cabinet"],
    ["cupboard", "Cupboard"],
    ["sideboards", "Sideboard"],
    ["bookshelf", "Bookshelf"],
    ["shelving_unit", "Shelving unit"],
    ["chest_of_drawers", "Chest of drawers"],
  ],
};
const APPLIANCES = ["fridge", "washing_machine", "standing_fan"];
const HOUSEHOLD_RULES: Array<[string, string]> = [
  ["", "Not needed"],
  ["preferred", "Preferred (rank higher, don't exclude)"],
  ["required", "Required (only show items the donor confirms meet it)"],
];

// A blank number field is "not given" (null), never 0.
// A whole number of cm where 0 is an answer (no step), or null when blank.
function cmOrNull(value: FormDataEntryValue | null): number | null {
  return value === null || String(value).trim() === "" ? null : Number(value);
}

function numberOrNull(value: FormDataEntryValue | null): number | null {
  const number = Number(value);
  return value !== null && String(value).trim() !== "" && number > 0 ? number : null;
}

function textOrNull(value: FormDataEntryValue | null): string | null {
  const text = value === null ? "" : String(value).trim();
  return text || null;
}

export default function CaseForm() {
  const navigate = useNavigate();
  const { config, categoryLabels, neighbourhoods } = useFormConfig();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [category, setCategory] = useState("");
  const [lift, setLift] = useState("");
  const [narrowEntrance, setNarrowEntrance] = useState(false);
  const [doorType, setDoorType] = useState("");

  const submit: SubmitEventHandler<HTMLFormElement> = async (event) => {
    event.preventDefault();

    setError("");
    setLoading(true);

    const data = new FormData(event.currentTarget);

    const components: Record<string, number> = {};
    if (category === "bed") {
      const parts = String(data.get("bedParts") ?? "");
      if (parts === "frame" || parts === "both") components.frame = 1;
      if (parts === "mattress" || parts === "both") components.mattress = 1;
    }
    const chairs = numberOrNull(data.get("chairs"));
    if (category === "table" && chairs) components.chairs = chairs;

    try {
      await api("/api/cases", {
        method: "POST",
        body: JSON.stringify({
          household: {
            summary: String(data.get("household")),
            petFree: textOrNull(data.get("petFree")),
            smokeFree: textOrNull(data.get("smokeFree")),
          },

          location: {
            city: "ReFurbish",

            district:
              config.neighbourhood && data.has("district")
                ? String(data.get("district"))
                : "",
          },

          priority: String(data.get("priority")),

          delivery: {
            // Yes / no / not sure; not asked at all (field turned off) is null.
            hasLift:
              config.hasLift && lift
                ? lift === "not_sure" ? "not_sure" : lift === "yes"
                : null,

            transportAvailable:
              config.delivery && data.has("transport")
                ? data.get("transport") === "yes"
                : false,

            deliverBy: textOrNull(data.get("deliverBy")),
            floor: data.get("floor") === "" || data.get("floor") === null ? null : Number(data.get("floor")),
            stairsFlights: data.get("stairsFlights") === "" || data.get("stairsFlights") === null
              ? null
              : Number(data.get("stairsFlights")),
            liftDoorWidthCm: numberOrNull(data.get("liftDoorWidthCm")),
            liftDepthCm: numberOrNull(data.get("liftDepthCm")),
            narrowEntrance,
            entranceWidthCm: narrowEntrance ? numberOrNull(data.get("entranceWidthCm")) : null,
            entranceHeightCm: narrowEntrance ? numberOrNull(data.get("entranceHeightCm")) : null,
            // All optional: what is left blank is taken as the standard HDB
            // single-leaf door (backend/app/rules.py door_profile).
            door: {
              type: doorType || null,
              doubleLeafOpens:
                doorType === "double" && data.get("doubleLeafOpens")
                  ? data.get("doubleLeafOpens") === "yes"
                  : null,
              gateWidthCm: numberOrNull(data.get("gateWidthCm")),
              doorHeightCm: numberOrNull(data.get("doorHeightCm")),
              stepHeightCm: cmOrNull(data.get("stepHeightCm")),
              corridorCeilingCm: numberOrNull(data.get("corridorCeilingCm")),
            },
          },

          needs:
            config.category && category
              ? [
                  {
                    category,
                    // Only the sizes that were filled in. Items too big for
                    // the space are not shown.
                    maxDimensionsCm: Object.fromEntries(
                      (["width", "depth", "height"] as const)
                        .map((side) => [side, Number(data.get(`space-${side}`))])
                        .filter(([, size]) => Number(size) > 0),
                    ),
                    subtype: textOrNull(data.get("subtype")) ?? "either",
                    halalRequired: data.get("halalRequired") === "yes",
                    ...(APPLIANCES.includes(category)
                      ? { mustWork: data.get("mustWork") !== "no" }
                      : {}),
                    components,
                    partialAcceptable: textOrNull(data.get("partialAcceptable")),
                    baseHeightCm: category === "bed" ? numberOrNull(data.get("baseHeightCm")) : null,
                  },
                ]
              : [],
        }),
      });

      navigate("/workspace");
    } catch (err) {
      console.error("Failed to create case:", err);

      setError(
        "We couldn't create this case. Please try again.",
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="page">
      <div className="page-heading">
        <div>
          <h1>New household case.</h1>

          <p>
            Record only what is necessary for a safe,
            practical match.
          </p>
        </div>
      </div>

      <form
        className="form"
        onSubmit={submit}
      >
        <div className="form-grid">
          {/* Case-specific field */}
          <FormField label="Household summary">
            <input
              name="household"
              placeholder="Parent with two children"
              required
            />
          </FormField>

          {/* Shared: neighbourhood */}
          {config.neighbourhood && (
            <FormField label="Neighbourhood">
              <select
                name="district"
                required
              >
                <option value="">
                  Select neighbourhood
                </option>

                {neighbourhoods.map((neighbourhood) => (
                  <option
                    key={neighbourhood}
                    value={neighbourhood}
                  >
                    {neighbourhood}
                  </option>
                ))}
              </select>
            </FormField>
          )}

          {/* Shared: category */}
          {config.category && (
            <FormField label="Furniture needed">
              <select
                name="category"
                required
                value={category}
                onChange={(event) => setCategory(event.target.value)}
              >
                <option value="">
                  Select furniture
                </option>

                {Object.entries(categoryLabels).map(
                  ([value, label]) => (
                    <option
                      key={value}
                      value={value}
                    >
                      {label}
                    </option>
                  ),
                )}
              </select>
            </FormField>
          )}

          {SUBTYPES[category] && (
            <FormField label="Type needed">
              <select name="subtype" defaultValue="either">
                {SUBTYPES[category].map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </select>
            </FormField>
          )}

          {/* Case-specific: the space the furniture has to fit in */}
          {config.category &&
            (["width", "depth", "height"] as const).map((side) => (
              <FormField
                key={side}
                label={`Space available: ${side} (cm, optional)`}
              >
                <input
                  name={`space-${side}`}
                  type="number"
                  min="1"
                />
              </FormField>
            ))}

          {category && (
            <FormField label="Halal item required?">
              <select name="halalRequired" defaultValue="no">
                <option value="no">No</option>
                <option value="yes">Yes (only items the donor says are halal are shown)</option>
              </select>
            </FormField>
          )}

          {APPLIANCES.includes(category) && (
            <FormField label="Must it be working normally?">
              <select name="mustWork" defaultValue="yes">
                <option value="yes">Yes</option>
                <option value="no">No</option>
              </select>
            </FormField>
          )}

          {category === "bed" && (
            <>
              <FormField label="What is needed?">
                <select name="bedParts" required defaultValue="">
                  <option value="">Choose one</option>
                  <option value="frame">Bed frame only</option>
                  <option value="mattress">Mattress only</option>
                  <option value="both">Bed frame and mattress</option>
                </select>
              </FormField>

              <FormField label="Bed base height (cm, optional, e.g. for wheelchair transfer)">
                <input name="baseHeightCm" type="number" min="1" max="150" />
              </FormField>
            </>
          )}

          {category === "table" && (
            <FormField label="Chairs needed with the table (optional)">
              <input name="chairs" type="number" min="1" max="20" />
            </FormField>
          )}

          {(category === "bed" || category === "table") && (
            <FormField label="Is a partial set acceptable?">
              <select name="partialAcceptable" defaultValue="">
                <option value="">Not stated (review each offer)</option>
                <option value="yes">Yes, e.g. a frame without a mattress</option>
                <option value="no">No, only a complete set</option>
              </select>
            </FormField>
          )}

          {/* Case-specific field */}
          <FormField label="Priority">
            <select
              name="priority"
              required
            >
              <option value="standard">
                Standard
              </option>

              <option value="high">
                High
              </option>

              <option value="urgent">
                Urgent
              </option>
            </select>
          </FormField>

          <FormField label="Needed by (optional)">
            <input name="deliverBy" type="date" />
          </FormField>

          {/* Shared: lift */}
          {config.hasLift && (
            <FormField label="Lift access">
              <select
                name="hasLift"
                required
                value={lift}
                onChange={(event) => setLift(event.target.value)}
              >
                <option value="">
                  Choose one
                </option>

                <option value="yes">
                  Yes
                </option>

                <option value="no">
                  No
                </option>

                <option value="not_sure">
                  Not sure
                </option>
              </select>
            </FormField>
          )}

          {lift === "yes" && (
            <>
              <FormField label="Lift door width (cm, optional; blank = standard HDB lift, 80 cm)">
                <input name="liftDoorWidthCm" type="number" min="1" />
              </FormField>
              <FormField label="Lift depth (cm, optional; blank = standard HDB lift, 140 cm)">
                <input name="liftDepthCm" type="number" min="1" />
              </FormField>
            </>
          )}

          {lift !== "yes" && (
            <>
              <FormField label="Floor (0 or 1 = ground floor, no lift needed)">
                <input name="floor" type="number" min="0" max="150" />
              </FormField>
              <FormField label="Flights of stairs (optional)">
                <input name="stairsFlights" type="number" min="0" max="150" />
              </FormField>
            </>
          )}

          <FormField label="Narrow entrance or corridor?">
            <select
              value={narrowEntrance ? "yes" : "no"}
              onChange={(event) => setNarrowEntrance(event.target.value === "yes")}
            >
              <option value="no">No</option>
              <option value="yes">Yes</option>
            </select>
          </FormField>

          {narrowEntrance && (
            <>
              <FormField label="Entrance clear width (cm)">
                <input name="entranceWidthCm" type="number" min="1" />
              </FormField>
              <FormField label="Entrance clear height (cm, optional)">
                <input name="entranceHeightCm" type="number" min="1" />
              </FormField>
            </>
          )}

          <FormField label="Main door type (optional)">
            <select value={doorType} onChange={(event) => setDoorType(event.target.value)}>
              <option value="">Not sure: check against a standard HDB door</option>
              <option value="single">Single leaf (3 × 7 ft)</option>
              <option value="double">Double leaf (4 × 7 ft)</option>
            </select>
          </FormField>

          {doorType === "double" && (
            <FormField label="Can the extra door panel be opened?">
              <select name="doubleLeafOpens" defaultValue="">
                <option value="">Not sure</option>
                <option value="yes">Yes</option>
                <option value="no">No</option>
              </select>
            </FormField>
          )}

          <FormField label="Gate clear width (cm, optional)">
            <input name="gateWidthCm" type="number" min="1" />
          </FormField>
          <FormField label="Door height (cm, optional; standard 213)">
            <input name="doorHeightCm" type="number" min="1" />
          </FormField>
          <FormField label="Step below the door (cm, optional; 0 if none)">
            <input name="stepHeightCm" type="number" min="0" max="100" step="1" />
          </FormField>
          <FormField label="Corridor ceiling height (cm, optional)">
            <input name="corridorCeilingCm" type="number" min="1" />
          </FormField>

          <FormField label="Pet-free home">
            <select name="petFree" defaultValue="">
              {HOUSEHOLD_RULES.map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
          </FormField>

          <FormField label="Smoke-free home">
            <select name="smokeFree" defaultValue="">
              {HOUSEHOLD_RULES.map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
          </FormField>

          {/* Shared: delivery / transport */}
          {config.delivery && (
            <FormField label="Collection transport">
              <select
                name="transport"
                required
              >
                <option value="no">
                  No
                </option>

                <option value="yes">
                  Yes
                </option>
              </select>
            </FormField>
          )}
        </div>

        {error && (
          <p className="error">
            {error}
          </p>
        )}

        <div className="actions">
          <Button disabled={loading}>
            {loading
              ? "Creating case..."
              : "Create case"}
          </Button>
        </div>
      </form>
    </main>
  );
}
