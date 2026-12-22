import type { ResolvedTheme } from "./theme";

/** Output of data/prep_risk.py. */
export interface RiskSection {
  route: string;
  cls: string;
  county: string | null;
  lenMi: number;
  lanes: number | null;
  speed: number | null;
  /** CMV crashes placed on the section over the whole period */
  n: number;
  /** fatal + incapacitating injury crashes */
  ka: number;
  /** crashes per mile per year */
  rate: number;
  kaRate: number;
  /** model-predicted crashes per mile per year */
  predRate: number;
  /** Empirical Bayes estimate minus predicted, per mile per year */
  excessRate: number;
  eb: number;
  pred: number;
  aadt: number | null;
  truck: number | null;
  /** crashes per 100 million vehicle miles */
  vmtRate: number | null;
  /** crashes per 100 million truck miles */
  truckRate: number | null;
  urban: boolean;
  traffic: boolean;
  /** 1 = highest excess; null when the section is too short to rank */
  rank: number | null;
  /** [lat, lon] lines */
  path: [number, number][][];
}

export interface RiskModelTerm {
  term: string;
  coef: number;
  rateRatio: number;
  lo: number;
  hi: number;
  p: number;
}

export interface RiskModel {
  n: number;
  alpha: number;
  aic: number;
  terms: RiskModelTerm[];
}

export interface RiskData {
  preliminary: boolean;
  source: string;
  years: number;
  period: string;
  snapMiles: number;
  cellMiles: number;
  minRankMiles: number;
  crashesOnRoutes: number;
  crashesPlaced: number;
  model: {
    type: string;
    baseline: string;
    withTraffic: RiskModel;
    withoutTraffic: RiskModel;
    sectionsWithTraffic: number;
  };
  segments: RiskSection[];
}

export type RiskMetric = "excessRate" | "vmtRate" | "truckRate" | "rate" | "kaRate" | "predRate";

export const RISK_METRICS: { id: RiskMetric; label: string; unit: string; diverging?: boolean; digits: number }[] = [
  { id: "excessRate", label: "Excess crashes", unit: "excess crashes per mile per year", diverging: true, digits: 2 },
  { id: "truckRate", label: "Per truck mile", unit: "crashes per 100M truck miles", digits: 0 },
  { id: "vmtRate", label: "Per vehicle mile", unit: "crashes per 100M vehicle miles", digits: 1 },
  { id: "rate", label: "Per mile", unit: "crashes per mile per year", digits: 2 },
  { id: "kaRate", label: "Fatal + serious", unit: "fatal + serious injury crashes per mile per year", digits: 3 },
  { id: "predRate", label: "Predicted", unit: "predicted crashes per mile per year", digits: 2 },
];

/** Readable names for the model's terms. */
export const TERM_LABEL: Record<string, string> = {
  const: "Intercept",
  cls_motorway: "Freeway (vs secondary highway)",
  cls_trunk: "Expressway / major highway",
  cls_primary: "Primary highway",
  "laneBand_3": "3 lanes (vs 2)",
  "laneBand_4": "4 lanes",
  "laneBand_5+": "5+ lanes",
  laneBand_unknown: "Lanes unknown",
  "speedBand_<=40": "Speed limit 40 mph or less",
  "speedBand_45-50": "Speed limit 45-50 mph",
  "speedBand_55-60": "Speed limit 55-60 mph",
  "speedBand_65+": "Speed limit 65+ mph",
  urban: "Urban area (vs rural)",
  lnAADT: "Traffic: double the AADT",
  truckShare: "Truck share: 0% to 100%",
};

// Sequential: pale to deep red. Diverging: blue (fewer than expected) to red (more).
const SEQ: Record<ResolvedTheme, string[]> = {
  light: ["#fde7c7", "#f9b77a", "#ef7f45", "#d64a1e", "#9f1d10"],
  dark: ["#5b4a33", "#a2743d", "#e0904a", "#f2645a", "#ff9a8f"],
};
const DIV: Record<ResolvedTheme, string[]> = {
  light: ["#2b6cb0", "#93b8de", "#c9ccd1", "#f2a36b", "#d64a1e", "#9f1d10"],
  dark: ["#6b95ff", "#4a5f8f", "#4b5260", "#b8713c", "#f2645a", "#ff9a8f"],
};

export interface RiskScale {
  colors: string[];
  /** upper bound of each bin except the last */
  breaks: number[];
  colorFor: (v: number | null) => string;
  labels: string[];
  none: string;
}

function quantile(sorted: number[], q: number) {
  if (!sorted.length) return 0;
  const i = Math.min(sorted.length - 1, Math.max(0, Math.round(q * (sorted.length - 1))));
  return sorted[i];
}

function fmtNum(v: number, digits: number) {
  return v.toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: 0 });
}

/** Color bins: quantiles for rates; for excess, below/above zero split around "as expected". */
export function riskScale(sections: RiskSection[], metric: RiskMetric, theme: ResolvedTheme): RiskScale {
  const m = RISK_METRICS.find((x) => x.id === metric)!;
  const vals = sections.map((s) => s[metric]).filter((v): v is number => v != null).sort((a, b) => a - b);
  const none = theme === "dark" ? "#3a3f48" : "#d5d9df";
  let colors: string[];
  let breaks: number[];
  if (m.diverging) {
    const pos = vals.filter((v) => v > 0);
    colors = DIV[theme];
    breaks = [-0.5, -0.05, 0.05, quantile(pos, 0.75), quantile(pos, 0.95)];
  } else {
    colors = SEQ[theme];
    const nz = vals.filter((v) => v > 0);
    breaks = [0.2, 0.4, 0.6, 0.8].map((q) => quantile(nz, q));
  }
  const colorFor = (v: number | null) => {
    if (v == null) return none;
    let i = 0;
    while (i < breaks.length && v > breaks[i]) i++;
    return colors[i];
  };
  const labels = colors.map((_, i) => {
    const lo = i === 0 ? null : breaks[i - 1];
    const hi = i === breaks.length ? null : breaks[i];
    if (lo == null) return `≤ ${fmtNum(hi!, m.digits + 1)}`;
    if (hi == null) return `> ${fmtNum(lo, m.digits + 1)}`;
    return `${fmtNum(lo, m.digits + 1)} – ${fmtNum(hi, m.digits + 1)}`;
  });
  if (m.diverging) {
    labels[0] = "Well below expected";
    labels[1] = "Below expected";
    labels[2] = "About as expected";
  }
  return { colors, breaks, colorFor, labels, none };
}
