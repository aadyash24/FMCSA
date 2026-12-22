import { useCallback, useMemo, useState } from "react";
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Cell } from "recharts";
import { fmt } from "../lib/crashes";
import { useJson } from "../lib/useJson";
import type { ModeProps } from "../lib/modeProps";
import { chartTheme } from "../lib/chartTheme";
import type { RiskData, RiskMetric } from "../lib/risk";
import { RISK_METRICS, TERM_LABEL, riskScale } from "../lib/risk";
import DashboardGrid from "../components/DashboardGrid";
import RiskLayer from "../components/RiskLayer";
import { Callout, Indicator, Panel } from "../components/Widgets";
import "./DataExploration.css";
import "./RiskAssessment.css";

type RouteFilter = "all" | "I" | "USSR";
const ROUTE_FILTERS: { id: RouteFilter; label: string }[] = [
  { id: "all", label: "All routes" },
  { id: "I", label: "Interstates" },
  { id: "USSR", label: "US & state routes" },
];

export default function RiskAssessment({ theme, renderMap }: ModeProps) {
  // Loaded only when this tab opens: the section file is a few MB.
  const { data: risk, error: riskError } = useJson<RiskData>("risk.json");
  const { axis, grid, tip } = chartTheme(theme);
  const [metric, setMetric] = useState<RiskMetric>("excessRate");
  const [routeFilter, setRouteFilter] = useState<RouteFilter>("all");
  const [selected, setSelected] = useState<number | null>(null);
  const onSelect = useCallback((i: number) => setSelected(i), []);

  const sections = useMemo(() => {
    if (!risk) return [];
    return risk.segments.filter((s) =>
      routeFilter === "all" ? true : routeFilter === "I" ? s.route.startsWith("I-") : !s.route.startsWith("I-")
    );
  }, [risk, routeFilter]);
  // Keep the scale fixed across route filters so colors mean the same thing.
  const scale = useMemo(() => riskScale(risk?.segments ?? [], metric, theme), [risk, metric, theme]);
  const m = RISK_METRICS.find((x) => x.id === metric)!;

  const ranked = useMemo(
    () =>
      sections
        .map((s, i) => ({ s, i }))
        .filter(({ s }) => s.rank != null)
        .sort((a, b) => (a.s.rank ?? 0) - (b.s.rank ?? 0)),
    [sections]
  );
  const top = ranked.slice(0, 25);

  const byRoute = useMemo(() => {
    const acc = new Map<string, { route: string; excess: number; miles: number; n: number }>();
    for (const s of sections) {
      const r = acc.get(s.route) ?? { route: s.route, excess: 0, miles: 0, n: 0 };
      r.excess += (s.eb - s.pred) / (risk?.years ?? 1);
      r.miles += s.lenMi;
      r.n += s.n;
      acc.set(s.route, r);
    }
    return [...acc.values()]
      .filter((r) => r.miles >= 5)
      .map((r) => ({ ...r, excess: +r.excess.toFixed(1) }))
      .sort((a, b) => b.excess - a.excess)
      .slice(0, 15);
  }, [sections, risk]);

  if (riskError) return <div className="app-loading">Couldn't load risk sections: {riskError}</div>;
  if (!risk) return <div className="app-loading">Loading risk sections…</div>;

  const sel = selected != null ? sections[selected] : null;
  const above = sections.filter((s) => s.rank != null && s.excessRate > 0.05).length;
  const rankable = sections.filter((s) => s.rank != null).length;
  const miles = sections.reduce((a, s) => a + s.lenMi, 0);
  const placed = sections.reduce((a, s) => a + s.n, 0);
  const withTraffic = sections.filter((s) => s.traffic).length;

  const legend = (
    <div className="risk-legend">
      <div className="tn-map-legend__head">
        <span>{m.label}</span>
      </div>
      <p className="risk-legend__unit">{m.unit}</p>
      <ul className="tn-map-legend__list">
        {[...scale.colors].reverse().map((c, k) => {
          const i = scale.colors.length - 1 - k;
          return (
            <li key={c}>
              <label>
                <span className="swatch" style={{ background: c }} />
                <span className="swatch-label">{scale.labels[i]}</span>
              </label>
            </li>
          );
        })}
        <li>
          <label>
            <span className="swatch" style={{ background: scale.none }} />
            <span className="swatch-label">No value (no traffic data)</span>
          </label>
        </li>
      </ul>
      <p className="tn-map-legend__count">Click a section for its numbers.</p>
    </div>
  );

  const map = renderMap({
    networkOnly: true,
    rows: [],
    overlay: (
      <RiskLayer sections={sections} metric={metric} scale={scale} theme={theme} selected={selected} onSelect={onSelect} />
    ),
    overlayLegend: legend,
  });

  const kpis = (
    <>
      <Indicator size="lg" label="Road sections screened" value={fmt(rankable)} sub={`${fmt(Math.round(miles))} miles · ${risk.period}`} />
      <Indicator
        label="Above expected"
        value={fmt(above)}
        sub={`${((100 * above) / Math.max(1, rankable)).toFixed(0)}% of ranked sections`}
      />
      <div className="kpi-pair">
        <Indicator label="CMV crashes placed" value={fmt(placed)} sub={`of ${fmt(risk.crashesOnRoutes)} on these routes`} />
        <Indicator label="With traffic data" value={`${((100 * withTraffic) / Math.max(1, sections.length)).toFixed(0)}%`} sub="of sections" />
      </div>
      <Callout>
        Preliminary method for discussion. Covers the whole period; the year and other filters don't apply to this tab.
      </Callout>
    </>
  );

  const picker = (
    <Panel title="Measure" className="grow-0" note={m.unit}>
      <div className="corridor-classes risk-chips">
        {RISK_METRICS.map((x) => (
          <button
            key={x.id}
            type="button"
            className={`chip${x.id === metric ? " chip--on" : ""}`}
            onClick={() => setMetric(x.id)}
          >
            {x.label}
          </button>
        ))}
      </div>
      <div className="corridor-classes">
        {ROUTE_FILTERS.map((f) => (
          <button
            key={f.id}
            type="button"
            className={`chip${f.id === routeFilter ? " chip--on" : ""}`}
            onClick={() => {
              setRouteFilter(f.id);
              setSelected(null);
            }}
          >
            {f.label}
          </button>
        ))}
      </div>
      {sel && (
        <div className="risk-selected">
          <strong>{sel.route}</strong> · {sel.county ?? "?"} County · {sel.lenMi} mi · {sel.cls}
          <br />
          {sel.n} CMV crashes vs {sel.pred} predicted · {sel.ka} fatal or serious
          {sel.aadt != null && (
            <>
              <br />
              AADT {fmt(sel.aadt)} · trucks {sel.truck != null ? fmt(sel.truck) : "n/a"} · {sel.lanes ?? "?"} lanes ·{" "}
              {sel.speed ?? "?"} mph
            </>
          )}
          <br />
          <button type="button" className="link-btn" onClick={() => setSelected(null)}>
            clear selection
          </button>
        </div>
      )}
    </Panel>
  );

  const routesChart = (
    <Panel title="Routes with the most excess crashes" note="Excess CMV crashes per year, summed over each route's sections (routes with 5+ miles)">
      <div className="chart-fill">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={byRoute} layout="vertical" margin={{ left: 4, right: 16 }}>
            <CartesianGrid strokeDasharray="3 3" stroke={grid} horizontal={false} />
            <XAxis type="number" stroke={axis} fontSize={11} />
            <YAxis dataKey="route" type="category" width={64} stroke={axis} fontSize={10.5} interval={0} />
            <Tooltip
              contentStyle={tip}
              formatter={(v, _n, p) => {
                const r = p.payload as { miles: number; n: number };
                return [`${v} per year · ${fmt(r.n)} crashes on ${r.miles.toFixed(0)} mi`, "Excess"];
              }}
            />
            <Bar dataKey="excess" radius={[0, 3, 3, 0]}>
              {byRoute.map((r) => (
                <Cell key={r.route} fill={r.excess >= 0 ? scale.colors[scale.colors.length - 2] : scale.colors[0]} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </Panel>
  );

  const topTable = (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Rank</th>
            <th>Route</th>
            <th>County</th>
            <th>Miles</th>
            <th>Crashes</th>
            <th>Predicted</th>
            <th>Excess / mi / yr</th>
            <th>Per 100M truck mi</th>
            <th>AADT</th>
          </tr>
        </thead>
        <tbody>
          {top.map(({ s, i }) => (
            <tr key={i} className={i === selected ? "is-selected" : undefined} onClick={() => setSelected(i)} style={{ cursor: "pointer" }}>
              <td>{s.rank}</td>
              <td>{s.route}</td>
              <td>{s.county ?? "—"}</td>
              <td className="tnum">{s.lenMi}</td>
              <td className="tnum">{fmt(s.n)}</td>
              <td className="tnum">{s.pred}</td>
              <td className="tnum">{s.excessRate.toFixed(2)}</td>
              <td className="tnum">{s.truckRate ?? "—"}</td>
              <td className="tnum">{s.aadt != null ? fmt(s.aadt) : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

  const mt = risk.model.withTraffic;
  const modelTable = (
    <div className="table-wrap">
      <p className="risk-note">
        Negative binomial model of CMV crashes per section ({fmt(mt.n)} sections with traffic data), offset by section
        length x years. Rate ratio = how many times more crashes than the baseline ({risk.model.baseline}), holding the
        rest equal. Overdispersion alpha = {mt.alpha}.
      </p>
      <table>
        <thead>
          <tr>
            <th>Term</th>
            <th>Rate ratio</th>
            <th>95% CI</th>
            <th>p</th>
          </tr>
        </thead>
        <tbody>
          {mt.terms
            .filter((t) => t.term !== "const")
            .map((t) => (
              <tr key={t.term}>
                <td>{TERM_LABEL[t.term] ?? t.term}</td>
                {t.term === "lnAADT" ? (
                  <>
                    <td className="tnum">{(2 ** t.coef).toFixed(2)}</td>
                    <td className="tnum">
                      {(2 ** Math.log(t.lo)).toFixed(2)} – {(2 ** Math.log(t.hi)).toFixed(2)}
                    </td>
                  </>
                ) : (
                  <>
                    <td className="tnum">{t.rateRatio}</td>
                    <td className="tnum">
                      {t.lo} – {t.hi}
                    </td>
                  </>
                )}
                <td className="tnum">{t.p < 0.001 ? "<0.001" : t.p.toFixed(3)}</td>
              </tr>
            ))}
        </tbody>
      </table>
    </div>
  );

  const about = (
    <>
      <p>
        Each interstate, US route and state route is cut into sections of about a mile. CMV crashes are placed on the
        nearest section of the route type the officer coded, within {risk.snapMiles} mi. Road attributes come from
        OpenStreetMap (lanes, speed) and FHWA's Highway Performance Monitoring System (traffic, truck traffic, lanes,
        speed limit, urban/rural) for 2024.
      </p>
      <p>
        A negative binomial model predicts how many CMV crashes a section like each one would have for its road type,
        size and traffic. Empirical Bayes then blends that prediction with the section's own count, so a section with
        one bad year is not over-ranked. <b>Excess crashes</b> is that blended estimate minus the prediction: above zero
        means more crashes than similar roads carrying similar traffic. Sections shorter than {risk.minRankMiles} mi are
        drawn but not ranked.
      </p>
      <p>
        Limits: one year of traffic stands in for the whole period; crash locations and route codes come from the
        police report; this measures where crashes concentrate, not who was at fault.
      </p>
    </>
  );

  return (
    <DashboardGrid
      kpis={kpis}
      map={map}
      about={about}
      mapCaption={
        <>
          {m.label} · {risk.period}
          {sel ? ` · ${sel.route}, ${sel.county ?? ""} County` : " · click a section"}
        </>
      }
      side={
        <>
          {picker}
          {routesChart}
        </>
      }
      bottom={
        <Panel
          className="grow-2"
          tabs={[
            { label: `Top ${top.length} sections`, content: topTable },
            { label: "Prediction model", content: modelTable },
          ]}
        />
      }
    />
  );
}
