import React from "react";
import type { PresetGeometry } from "../lib/printerPresets";
import { bedExtent, instanceBounds, placeInstance, type PlateInstance, type PlateVerdict } from "../lib/plates";

type Props = { geometry: PresetGeometry; instances: PlateInstance[]; selected: string | null; disabled: boolean;
  verdict: PlateVerdict | null; onSelect: (id: string) => void; onChange: (instance: PlateInstance) => void };

export default function PlateCanvas({ geometry, instances, selected, disabled, verdict, onSelect, onChange }: Props) {
  const svg = React.useRef<SVGSVGElement>(null);
  const drag = React.useRef<{ id: number; instance: PlateInstance; pointer: DOMPoint; x: number; y: number } | null>(null);
  const { width, depth } = bedExtent(geometry), padding = Math.max(width, depth) * .04;
  const point = (event: React.PointerEvent) => {
    const matrix = svg.current?.getScreenCTM();
    return matrix ? new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse()) : null;
  };
  const points = (polygon: { x: number; y: number }[]) => polygon.map(p => `${p.x},${depth - p.y}`).join(" ");
  const end = () => { drag.current = null; };
  return <figure className="min-w-0">
    <svg ref={svg} role="group" aria-label="Interactive plate layout, top view" viewBox={`${-padding} ${-padding} ${width + padding*2} ${depth + padding*2}`}
      className="h-[22rem] w-full rounded-lg border border-panel-strong bg-panel sm:h-[30rem]" style={{ touchAction: disabled ? "auto" : "none" }}
      onPointerMove={event => {
        const active = drag.current, current = point(event);
        if (!active || active.id !== event.pointerId || !current || disabled) return;
        onChange(placeInstance(active.instance, active.x + current.x - active.pointer.x, active.y - current.y + active.pointer.y));
      }} onPointerUp={end} onPointerCancel={end} onLostPointerCapture={end}>
      <polygon points={points(geometry.bed_polygon_mm || [])} fill="#1e293b" stroke="#94a3b8" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
      {(geometry.exclusion_polygons_mm || []).map((polygon, index) => <polygon key={index} points={points(polygon)}
        fill="#92400e" stroke="#fbbf24" strokeDasharray="4 3" strokeWidth="1.5" vectorEffect="non-scaling-stroke"><title>Excluded region</title></polygon>)}
      {instances.map((instance, index) => {
        const bounds = instanceBounds(instance);
        if (!bounds) return null;
        const invalid = !!verdict?.instances.find(row => row.id === instance.id)?.reasons.length;
        return <g key={instance.id} role="button" tabIndex={0} aria-pressed={selected === instance.id}
          aria-label={`Instance ${index + 1}: ${instance.source.filename}${invalid ? ", layout warning" : ""}`}
          onFocus={() => onSelect(instance.id)} onClick={() => onSelect(instance.id)}
          onPointerDown={event => {
            onSelect(instance.id);
            if (disabled || event.button !== 0) return;
            const pointer = point(event);
            if (!pointer) return;
            event.preventDefault();
            svg.current?.setPointerCapture(event.pointerId);
            drag.current = { id: event.pointerId, instance, pointer, x: bounds.min[0], y: bounds.min[1] };
          }} onKeyDown={event => {
            if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onSelect(instance.id); return; }
            if (disabled || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
            event.preventDefault(); const step = event.shiftKey ? 10 : 1;
            onChange(placeInstance(instance, bounds.min[0] + (event.key === "ArrowLeft" ? -step : event.key === "ArrowRight" ? step : 0),
              bounds.min[1] + (event.key === "ArrowDown" ? -step : event.key === "ArrowUp" ? step : 0)));
          }} style={{ cursor: disabled ? "pointer" : "grab", outlineOffset: "2px" }}>
          <rect x={bounds.min[0]} y={depth - bounds.max[1]} width={bounds.max[0] - bounds.min[0]} height={bounds.max[1] - bounds.min[1]}
            fill={invalid ? "#b45309" : "#2563eb"} fillOpacity=".65" stroke={selected === instance.id ? "#f8fafc" : invalid ? "#fbbf24" : "#93c5fd"}
            strokeWidth={selected === instance.id ? 3 : 1.5} vectorEffect="non-scaling-stroke" />
          <text x={(bounds.min[0] + bounds.max[0])/2} y={depth - (bounds.min[1] + bounds.max[1])/2} textAnchor="middle" dominantBaseline="middle"
            fill="white" fontSize={Math.max(width, depth) / 35} pointerEvents="none">{index + 1}</text>
        </g>;
      })}
    </svg>
    <figcaption className="mt-2 text-xs text-muted">Conservative bounding boxes, not model silhouettes. Amber bed regions are excluded. Drag an instance, use arrow keys (Shift: 10 mm), or enter exact positions. Geometry checks are not print-safety certification.</figcaption>
  </figure>;
}
