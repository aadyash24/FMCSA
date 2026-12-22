import { useEffect, useMemo } from "react";
import { useMap } from "react-leaflet";
import L from "leaflet";
import type { RiskMetric, RiskScale, RiskSection } from "../lib/risk";
import { RISK_METRICS } from "../lib/risk";
import type { ResolvedTheme } from "../lib/theme";

const PANE = "risk";

function popupHtml(s: RiskSection, metric: RiskMetric) {
  const m = RISK_METRICS.find((x) => x.id === metric)!;
  const v = s[metric];
  const line = (k: string, val: string | number | null) => (val == null ? "" : `${k}: <b>${val}</b><br/>`);
  return (
    `<strong>${s.route}</strong>${s.county ? ` · ${s.county} County` : ""}<br/>` +
    `<span style="opacity:.75">${s.cls} · ${s.lenMi} mi${s.rank ? ` · rank ${s.rank}` : ""}</span><br/>` +
    `${m.label}: <b>${v == null ? "n/a" : v}</b> <span style="opacity:.7">(${m.unit})</span><br/>` +
    line("CMV crashes", s.n) +
    line("Predicted", s.pred) +
    line("Fatal + serious", s.ka) +
    line("AADT", s.aadt?.toLocaleString() ?? null) +
    line("Truck AADT", s.truck?.toLocaleString() ?? null) +
    line("Lanes", s.lanes) +
    line("Speed limit", s.speed ? `${s.speed} mph` : null)
  );
}

/** Draws every risk section on one canvas, colored by the chosen measure. */
export default function RiskLayer({
  sections,
  metric,
  scale,
  theme,
  selected,
  onSelect,
}: {
  sections: RiskSection[];
  metric: RiskMetric;
  scale: RiskScale;
  theme: ResolvedTheme;
  selected: number | null;
  onSelect: (i: number) => void;
}) {
  const map = useMap();
  const renderer = useMemo(() => {
    if (!map.getPane(PANE)) map.createPane(PANE).style.zIndex = "430";
    return L.canvas({ pane: PANE, tolerance: 4 });
  }, [map]);

  useEffect(() => {
    const group = L.layerGroup().addTo(map);
    // Draw the higher values last so they sit on top where sections overlap.
    const order = sections.map((_, i) => i).sort((a, b) => (sections[a][metric] ?? -1e9) - (sections[b][metric] ?? -1e9));
    for (const i of order) {
      const s = sections[i];
      const isInterstate = s.route.startsWith("I-");
      const line = L.polyline(s.path, {
        renderer,
        color: scale.colorFor(s[metric]),
        weight: isInterstate ? 4 : 2.6,
        opacity: 0.95,
        bubblingMouseEvents: false,
      });
      line.bindPopup(popupHtml(s, metric));
      line.on("click", () => onSelect(i));
      group.addLayer(line);
    }
    if (selected != null && sections[selected]) {
      const s = sections[selected];
      L.polyline(s.path, { renderer, color: theme === "dark" ? "#ffffff" : "#111827", weight: 9, opacity: 0.85, interactive: false }).addTo(group);
      L.polyline(s.path, { renderer, color: scale.colorFor(s[metric]), weight: 5, opacity: 1, interactive: false }).addTo(group);
    }
    return () => {
      group.remove();
    };
  }, [map, renderer, sections, metric, scale, theme, selected, onSelect]);

  useEffect(() => {
    if (selected == null || !sections[selected]) return;
    map.flyToBounds(L.latLngBounds(sections[selected].path.flat()), { maxZoom: 12, duration: 0.6, padding: [40, 40] });
  }, [map, selected, sections]);

  return null;
}
