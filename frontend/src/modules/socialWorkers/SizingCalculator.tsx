import { useRef } from "react";
import type { KeyboardEvent, PointerEvent, ReactNode } from "react";

import { CHAIR_PULL_OUT_CM, WASHER_ALLOWANCE } from "../../common/caseSpec";
import type { Size } from "../../common/caseSpec";

type Key = keyof Size;

// PRD EPIC 5a Z01: an interactive sizing calculator. The dashed box is the
// space the worker measured; drag its edges (or use the arrow keys) and the
// number fields follow, and the other way round. A reference item of the
// chosen type is drawn inside, so "does a typical one fit" is visible.
export default function SizingCalculator({
  category,
  subtype,
  space,
  onChange,
  basis,
  reference,
  chairs,
  roomToOpenCm,
}: {
  category: string;
  subtype: string;
  space: Partial<Size>;
  onChange: (key: Key, value: number) => void;
  basis: string;
  reference: { size: Size; label: string } | null;
  chairs: number;
  roomToOpenCm: number | null;
}) {
  const dining = category === "table" && chairs > 0;
  const bed = category === "bed";
  const washerGross = category === "washing_machine" && basis === "gross";
  const side = washerGross ? WASHER_ALLOWANCE.side : 0;
  const rear = washerGross ? WASHER_ALLOWANCE.rear : 0;
  const above = washerGross && subtype === "top_load" ? WASHER_ALLOWANCE.aboveTopLoad : 0;
  const ref = reference?.size;

  // Chairs around a dining table: half on each long side, the room to pull
  // them out in front of each.
  const chairsTop = dining ? Math.ceil(chairs / 2) : 0;
  const chairsBottom = dining ? Math.floor(chairs / 2) : 0;
  const extraDepth = dining ? (chairsTop ? CHAIR_PULL_OUT_CM : 0) + (chairsBottom ? CHAIR_PULL_OUT_CM : 0) : 0;
  // What the reference needs, clearance included.
  const needs: Size | null = ref
    ? { width: ref.width + 2 * side, depth: ref.depth + rear + extraDepth, height: ref.height + above }
    : null;
  const fits =
    needs && space.width && space.depth
      ? {
          width: space.width >= needs.width,
          depth: space.depth >= needs.depth,
          height: !space.height || bed || space.height >= needs.height,
        }
      : null;
  const fitsAll = fits && fits.width && fits.depth && fits.height;

  return (
    <div className="sizing-calculator">
      <div className="sizing-views">
        <View
          title={bed ? "From above (width × length)" : "From above (width × depth)"}
          horizontal="width"
          vertical="depth"
          space={space}
          onChange={onChange}
          wall={!dining}
          draw={(scale, x0, y0) => (
            <>
              {washerGross && space.width && space.depth && (
                <g className="sizing-clearance">
                  <rect x={x0} y={y0} width={side * scale} height={space.depth * scale} />
                  <rect x={x0 + (space.width - side) * scale} y={y0} width={side * scale} height={space.depth * scale} />
                  <rect x={x0} y={y0} width={space.width * scale} height={rear * scale} />
                </g>
              )}
              {ref && (
                <g className={`sizing-item ${fits && !(fits.width && fits.depth) ? "misfit" : ""}`}>
                  <rect
                    x={x0 + side * scale}
                    y={y0 + (rear + (chairsTop ? CHAIR_PULL_OUT_CM : 0)) * scale}
                    width={ref.width * scale}
                    height={ref.depth * scale}
                    rx={category === "table" ? 4 : 2}
                  />
                  {bed && (
                    <rect
                      className="sizing-pillow"
                      x={x0 + (side + ref.width * 0.15) * scale}
                      y={y0 + 6 * scale}
                      width={ref.width * 0.7 * scale}
                      height={18 * scale}
                      rx={3}
                    />
                  )}
                  {dining &&
                    chairPositions(ref, chairsTop, chairsBottom).map(([cx, cy], index) => (
                      <rect
                        key={index}
                        className="sizing-chair"
                        x={x0 + cx * scale}
                        y={y0 + cy * scale}
                        width={45 * scale}
                        height={45 * scale}
                        rx={3}
                      />
                    ))}
                </g>
              )}
              {ref && roomToOpenCm !== null && !dining && (
                <rect
                  className="sizing-open-zone"
                  x={x0 + side * scale}
                  y={y0 + (rear + ref.depth) * scale}
                  width={ref.width * scale}
                  height={roomToOpenCm * scale}
                />
              )}
            </>
          )}
          extent={(s) => ({
            width: Math.max(s.width ?? 0, needs?.width ?? 0, 60),
            vertical: Math.max(s.depth ?? 0, (needs?.depth ?? 0) + (dining ? 0 : roomToOpenCm ?? 0), 60),
          })}
        />
        {!bed && (
          <View
            title="From the front (width × height)"
            horizontal="width"
            vertical="height"
            space={space}
            onChange={onChange}
            floor
            draw={(scale, x0, y0, boxHeight) =>
              ref && (
                <g className={`sizing-item ${fits && !(fits.width && fits.height) ? "misfit" : ""}`}>
                  {above > 0 && space.width && space.height && (
                    <rect
                      className="sizing-clearance"
                      x={x0}
                      y={y0 + boxHeight - (ref.height + above) * scale}
                      width={space.width * scale}
                      height={above * scale}
                    />
                  )}
                  <rect
                    x={x0 + side * scale}
                    y={y0 + boxHeight - ref.height * scale}
                    width={ref.width * scale}
                    height={ref.height * scale}
                    rx={2}
                  />
                </g>
              )
            }
            extent={(s) => ({
              width: Math.max(s.width ?? 0, needs?.width ?? 0, 60),
              vertical: Math.max(s.height ?? 0, needs?.height ?? 0, 60),
            })}
          />
        )}
      </div>

      <p className="sizing-verdict" aria-live="polite">
        {!reference
          ? "Enter or drag the space to size it."
          : !fits
            ? `For scale: ${reference.label}, ${sizeText(reference.size, bed)}.`
            : fitsAll
              ? `✓ ${capitalise(reference.label)} (${sizeText(reference.size, bed)}) fits this space.`
              : `✕ ${capitalise(reference.label)} (${sizeText(reference.size, bed)}) needs more room: ${shortfall(needs!, space, fits, bed)}.`}
      </p>
      <ul className="sizing-legend">
        <li><i className="key-space" /> The space you measured</li>
        {reference && <li><i className="key-item" /> {capitalise(reference.label)}</li>}
        {washerGross && <li><i className="key-clearance" /> Clearance taken off ({WASHER_ALLOWANCE.side} cm each side, {WASHER_ALLOWANCE.rear} cm behind{above ? `, ${above} cm above` : ""})</li>}
        {dining && <li><i className="key-item" /> {chairs} chairs, with {CHAIR_PULL_OUT_CM} cm to pull them out</li>}
        {roomToOpenCm !== null && !dining && reference && <li><i className="key-open" /> Room in front to open it ({roomToOpenCm} cm)</li>}
      </ul>
    </div>
  );
}

function chairPositions(table: Size, top: number, bottom: number): Array<[number, number]> {
  const out: Array<[number, number]> = [];
  const place = (count: number, y: number) => {
    for (let i = 0; i < count; i += 1) {
      const slot = table.width / count;
      out.push([slot * i + (slot - 45) / 2, y]);
    }
  };
  place(top, CHAIR_PULL_OUT_CM - 45 + 5);
  place(bottom, (top ? CHAIR_PULL_OUT_CM : 0) + table.depth - 5);
  return out;
}

function sizeText(size: Size, bed: boolean) {
  return bed ? `${size.width} × ${size.depth} cm` : `${size.width} × ${size.depth} × ${size.height} cm`;
}

function capitalise(text: string) {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function shortfall(needs: Size, space: Partial<Size>, fits: Record<Key, boolean>, bed: boolean) {
  const parts: string[] = [];
  if (!fits.width) parts.push(`${round(needs.width - (space.width ?? 0))} cm more width`);
  if (!fits.depth) parts.push(`${round(needs.depth - (space.depth ?? 0))} cm more ${bed ? "length" : "depth"}`);
  if (!fits.height) parts.push(`${round(needs.height - (space.height ?? 0))} cm more height`);
  return parts.join(", ");
}

function round(value: number) {
  return Math.round(value * 10) / 10;
}

const VIEW_W = 300;
const VIEW_H = 240;
const PAD = 28;
const MIN_CM = 10;
const MAX_CM = 500;

// One view: a dashed box whose right edge sets ``horizontal`` and whose far
// edge (bottom from above, top from the front) sets ``vertical``.
function View({
  title,
  horizontal,
  vertical,
  space,
  onChange,
  draw,
  extent,
  wall = false,
  floor = false,
}: {
  title: string;
  horizontal: Key;
  vertical: Key;
  space: Partial<Size>;
  onChange: (key: Key, value: number) => void;
  draw: (scale: number, x0: number, y0: number, boxHeight: number) => ReactNode;
  extent: (space: Partial<Size>) => { width: number; vertical: number };
  wall?: boolean;
  floor?: boolean;
}) {
  const svg = useRef<SVGSVGElement>(null);
  // The scale is held while dragging, so the box doesn't rescale under the pointer.
  const frozen = useRef<number | null>(null);
  const span = extent(space);
  const scale =
    frozen.current ?? Math.min((VIEW_W - 2 * PAD) / (span.width * 1.2), (VIEW_H - 2 * PAD) / (span.vertical * 1.2));
  const w = (space[horizontal] ?? 0) * scale;
  const h = (space[vertical] ?? 0) * scale;
  const set = Boolean(space[horizontal] && space[vertical]);
  // From the front the floor is at the bottom, so the box grows upward.
  const x0 = PAD;
  const baseline = VIEW_H - PAD;
  const y0 = floor ? baseline - h : PAD;

  const toCm = (event: PointerEvent<SVGElement>, key: Key) => {
    const matrix = svg.current?.getScreenCTM();
    if (!matrix) return;
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
    const px = key === horizontal ? point.x - x0 : floor ? baseline - point.y : point.y - PAD;
    onChange(key, clamp(Math.round(px / (frozen.current ?? scale))));
  };
  const handle = (key: Key) => ({
    onPointerDown: (event: PointerEvent<SVGElement>) => {
      frozen.current = scale;
      event.currentTarget.setPointerCapture(event.pointerId);
    },
    onPointerMove: (event: PointerEvent<SVGElement>) => {
      if (frozen.current !== null) toCm(event, key);
    },
    onPointerUp: () => {
      frozen.current = null;
    },
    onPointerCancel: () => {
      frozen.current = null;
    },
    onKeyDown: (event: KeyboardEvent<SVGElement>) => {
      const step = event.shiftKey ? 10 : 1;
      const grow = key === horizontal ? "ArrowRight" : floor ? "ArrowUp" : "ArrowDown";
      const shrink = key === horizontal ? "ArrowLeft" : floor ? "ArrowDown" : "ArrowUp";
      if (event.key !== grow && event.key !== shrink) return;
      event.preventDefault();
      const current = space[key] ?? 0;
      onChange(key, clamp(current + (event.key === grow ? step : -step)));
    },
    tabIndex: 0,
    role: "slider",
    "aria-label": `Space ${key === "depth" && title.includes("length") ? "length" : key} in cm`,
    "aria-valuenow": space[key] ?? 0,
    "aria-valuemin": MIN_CM,
    "aria-valuemax": MAX_CM,
  });

  return (
    <figure className="sizing-view">
      <figcaption>{title}</figcaption>
      <svg ref={svg} viewBox={`0 0 ${VIEW_W} ${VIEW_H}`} role="group" aria-label={title}>
        <defs>
          <pattern id="sizing-hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="6" />
          </pattern>
        </defs>
        {wall && <line className="sizing-wall" x1={PAD - 8} y1={PAD} x2={VIEW_W - 8} y2={PAD} />}
        {floor && <line className="sizing-wall" x1={PAD - 8} y1={baseline} x2={VIEW_W - 8} y2={baseline} />}
        {draw(scale, x0, floor ? baseline - h : PAD, h)}
        {set ? (
          <>
            <rect className="sizing-space" x={x0} y={y0} width={w} height={h} />
            <text className="sizing-dim" x={x0 + w / 2} y={floor ? y0 - 6 : y0 + h + 14} textAnchor="middle">
              {space[horizontal]} cm
            </text>
            <text
              className="sizing-dim"
              x={x0 + w + 8}
              y={y0 + h / 2}
              dominantBaseline="middle"
            >
              {space[vertical]} cm
            </text>
            <line className="sizing-handle" x1={x0 + w} y1={y0} x2={x0 + w} y2={y0 + h} {...handle(horizontal)} tabIndex={-1} />
            <line
              className="sizing-handle vertical"
              x1={x0}
              y1={floor ? y0 : y0 + h}
              x2={x0 + w}
              y2={floor ? y0 : y0 + h}
              {...handle(vertical)}
              tabIndex={-1}
            />
            <circle className="sizing-grip" cx={x0 + w} cy={y0 + h * 0.25} r={6} {...handle(horizontal)} />
            <circle className="sizing-grip vertical" cx={x0 + w * 0.82} cy={floor ? y0 : y0 + h} r={6} {...handle(vertical)} />
          </>
        ) : (
          <text className="sizing-dim" x={VIEW_W / 2} y={PAD - 10} textAnchor="middle">
            {space[horizontal]
              ? `Add the ${vertical === "depth" && title.includes("length") ? "length" : vertical} to check it`
              : `Enter the ${horizontal} and ${vertical === "depth" && title.includes("length") ? "length" : vertical} to draw the space`}
          </text>
        )}
      </svg>
    </figure>
  );
}

function clamp(value: number) {
  return Math.min(MAX_CM, Math.max(MIN_CM, value));
}
