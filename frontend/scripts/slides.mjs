#!/usr/bin/env node
// Render slide_data.json (from `python -m enamine.frontend.slides`) into a PPTX.
// The script only lays out values that Python already picked and formatted;
// it does not compute statistics. Usage:
//   node frontend/scripts/slides.mjs --data OUT/slide_data.json --out OUT/enamine.pptx
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { writeFileSync } from "node:fs";
import JSZip from "jszip"; // dependency of pptxgenjs
import pptxgen from "pptxgenjs";

const args = Object.fromEntries(
  process.argv.slice(2).reduce((acc, cur, i, all) => {
    if (cur.startsWith("--")) acc.push([cur.slice(2), all[i + 1]]);
    return acc;
  }, []),
);
if (!args.data || !args.out) {
  console.error("usage: node slides.mjs --data slide_data.json --out deck.pptx");
  process.exit(2);
}
const data = JSON.parse(readFileSync(resolve(args.data), "utf-8"));

// ---------------------------------------------------------------- theme
const FONT_HEAD = "Georgia"; // installed with macOS and Windows; renders the same in Keynote PDF
const FONT_BODY = "Arial";
const COL = {
  ink: "1B2A3A", muted: "55657A", blue: "1F4E8C", teal: "1A9E9A", line: "C9D3DF",
  blueTint: "EAF1FA", tealTint: "E3F4F3", grey: "F2F4F7", white: "FFFFFF",
  good: "D3EEEC", goodInk: "0B5552", bad: "FBE1D8", badInk: "8A2B14",
  abstain: "ECEEF1", abstainInk: "444C56", warn: "C62828", pending: "7A8794",
};
const EC_COLORS = ["9DC3E6", "4A86C5", "1F4E8C"];
const CHANNEL_COLORS = ["1F4E8C", "8FB3E0", "1A9E9A", "E0A030", "B5452B"];
const X_COLORS = ["1F4E8C", "1A9E9A"];
const W = 13.333;
const M = 0.5;
const CW = W - 2 * M; // content width
const Y0 = 1.25; // content top
const BOX_Y = 5.8; // conclusion / limitation row
const BOX_H = 1.08;

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE";
pres.author = "Enamine team · Person 4";
pres.company = "Winter Omics Hackathon";
pres.subject = "Enamine Cell Painting · 4T1 і MDA-MB-231";
pres.title = `Enamine Cell Painting · ${data.run_id}`;
pres.theme = { headFontFace: FONT_HEAD, bodyFontFace: FONT_BODY };

const synthetic = data.mode === "synthetic";
const template = data.mode === "template";

function defineLayout(name, watermark) {
  const objects = [
    { placeholder: { options: { name: "title", type: "title", x: M, y: 0.32, w: CW, h: 0.8,
      fontFace: FONT_HEAD, fontSize: 30, bold: true, color: COL.blue, valign: "middle", align: "left",
      margin: 0 },
      text: "" } },
    { text: { text: data.footer, options: { x: M, y: 7.0, w: 7.6, h: 0.34, fontFace: FONT_BODY,
      fontSize: 11, color: COL.muted, margin: 0, valign: "middle" } } },
  ];
  if (watermark) {
    objects.unshift({ text: { text: "СИНТЕТИКА", options: { x: 1.2, y: 2.3, w: 11, h: 2.6,
      fontFace: FONT_BODY, fontSize: 120, bold: true, color: COL.warn, transparency: 88,
      rotate: -18, align: "center", valign: "middle", margin: 0 } } });
  }
  pres.defineSlideMaster({
    title: name,
    background: { color: COL.white },
    margin: [0.5, 0.5, 0.6, 0.5],
    objects,
    slideNumber: { x: 12.35, y: 7.0, w: 0.5, h: 0.34, fontFace: FONT_BODY, fontSize: 11,
      color: COL.muted, align: "right" },
  });
  return name;
}
// One content layout per mode: the synthetic variant carries a watermark.
const LAYOUT = synthetic ? "ENAMINE_SYNTHETIC" : "ENAMINE_CONTENT";
defineLayout(LAYOUT, synthetic);

// ---------------------------------------------------------------- helpers
const claimsOf = (slide) => Object.fromEntries(slide.claims.map((c) => [c.claim_id, c]));
const isOk = (c) => c && (c.status === "ok" || c.status === "task");
// Narrow cells show a dash for values that do not exist yet; captions say why.
const shortVal = (c) => (c.status === "template" || c.status === "pending" ? "—" : c.value);
const valueColor = (c) => (isOk(c) || c.status === "na" ? COL.ink : COL.pending);

function text(slide, value, opts) {
  slide.addText(value, { fontFace: FONT_BODY, color: COL.ink, margin: 0, isTextBox: true,
    valign: "top", ...opts });
}

function title(slide, s) {
  slide.addText(s.title, { placeholder: "title" });
}

function badge(slide) {
  if (!data.label) return;
  const color = synthetic ? COL.warn : COL.muted;
  slide.addText(data.label, { x: 7.9, y: 6.96, w: 4.3, h: 0.42, fontFace: FONT_BODY,
    fontSize: synthetic ? 16 : 13, bold: true, color, align: "center", valign: "middle",
    margin: 0, isTextBox: true, line: { color, width: 1.25 }, objectName: "ModeLabel" });
}

function boxes(slide, s, fontSize = 15) {
  const w = (CW - 0.3) / 2;
  const items = [
    ["Висновок", s.conclusion, COL.blueTint, COL.blue, M],
    ["Обмеження", s.limitation, COL.tealTint, "0E6E6B", M + w + 0.3],
  ];
  for (const [label, body, fill, ink, x] of items) {
    slide.addText(
      [
        { text: `${label}. `, options: { bold: true, color: ink } },
        { text: body, options: { color: COL.ink } },
      ],
      { x, y: BOX_Y, w, h: BOX_H, fontFace: FONT_BODY, fontSize, fill: { color: fill },
        margin: [6, 10, 6, 10], valign: "middle", isTextBox: true, objectName: label },
    );
  }
}

function caption(slide, value, x, y, w, opts = {}) {
  text(slide, value, { x, y, w, h: 0.3, fontSize: 14, bold: true, color: COL.teal,
    valign: "bottom", ...opts });
}

function frame(slide, x, y, w, h, label, heading) {
  if (heading) caption(slide, heading, x, y, w);
  const top = heading ? y + 0.35 : y;
  slide.addText(label, { shape: pres.shapes.RECTANGLE, x, y: top, w, h: h - (top - y),
    fill: { color: COL.grey }, line: { color: COL.line, width: 1, dashType: "dash" },
    fontFace: FONT_BODY, fontSize: 16, color: COL.muted, align: "center", valign: "middle",
    margin: 6, objectName: "Placeholder frame" });
}

function cellText(cell, claims) {
  if (cell.text !== undefined) return { text: cell.text, claim: null };
  const c = claims[cell.claim];
  return { text: c ? shortVal(c) : "NA", claim: c };
}

function table(slide, spec, claims, { x, y, w, colW, rowH = 0.32, fontSize = 14,
  toneFill = false, firstBold = true, colFont = {} }) {
  const head = spec.header.map((h) => ({ text: h, options: { bold: true, color: COL.white,
    fill: { color: COL.blue }, fontSize: fontSize - 1 } }));
  const body = spec.rows.map((row) => row.map((cell, j) => {
    const { text: t, claim } = cellText(cell, claims);
    const o = { color: claim ? valueColor(claim) : COL.ink, fontSize: colFont[j] || fontSize,
      bold: firstBold && j === 0, italic: claim ? !isOk(claim) && claim.status !== "na" : false };
    if (toneFill && claim) {
      const tone = { good: [COL.good, COL.goodInk], bad: [COL.bad, COL.badInk],
        abstain: [COL.abstain, COL.abstainInk] }[claim.tone];
      if (tone) Object.assign(o, { fill: { color: tone[0] }, color: tone[1] });
    }
    return { text: t, options: o };
  }));
  slide.addTable([head, ...body], { x, y, w, colW, rowH, fontFace: FONT_BODY, margin: [2, 6, 2, 6],
    valign: "middle", border: { type: "solid", pt: 0.75, color: COL.line }, autoPage: false });
}

function chart(slide, spec, claims, box, kind) {
  const { x, y, w, h } = box;
  if (!spec.ready) {
    frame(slide, x, y, w, h, spec.pending || data.template_frame, spec.title);
    return;
  }
  caption(slide, spec.title, x, y, w);
  const ids = spec.claims.map((id) => claims[id]);
  const series = spec.series.map((name) => ({
    name,
    labels: spec.categories,
    values: spec.categories.map((_, ci) => {
      const c = ids.filter((it) => it.meta.series === name)[ci];
      return c && typeof c.raw === "number" ? c.raw : 0; // NA is listed in na_note
    }),
  }));
  const common = {
    x, y: y + 0.35, w, h: h - 0.35 - (spec.na_note ? 0.3 : 0),
    catAxisLabelFontFace: FONT_BODY, valAxisLabelFontFace: FONT_BODY, legendFontFace: FONT_BODY,
    dataLabelFontFace: FONT_BODY, catAxisLabelFontSize: 14, valAxisLabelFontSize: 12,
    catAxisLabelColor: COL.ink, valAxisLabelColor: COL.muted, legendFontSize: 13,
    legendColor: COL.ink, showLegend: true, legendPos: "b",
    valGridLine: { color: "E3E8EE", size: 0.75 }, catGridLine: { style: "none" },
    valAxisLineShow: false, catAxisLineShow: true,
  };
  let options;
  if (kind === "stacked") {
    options = { ...common, h: common.h - 0.62, showLegend: false, barDir: "bar",
      barGrouping: "percentStacked", chartColors: CHANNEL_COLORS, valAxisLabelFormatCode: "0%",
      barGapWidthPct: 45, catAxisOrientation: "maxMin" };
    legend(slide, spec.series, CHANNEL_COLORS, x, y + h - 0.62 - (spec.na_note ? 0.3 : 0), w);
  } else {
    options = { ...common, barDir: "col", barGrouping: "clustered", chartColors: kind.colors,
      showLegend: kind.legend !== false,
      ...(kind.min !== undefined ? { valAxisMinVal: kind.min, valAxisMaxVal: kind.max } : {}),
      showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: kind.format,
      dataLabelFontSize: 12, dataLabelColor: COL.ink, valAxisLabelFormatCode: "0",
      barGapWidthPct: 60 };
  }
  slide.addChart(pres.charts.BAR, series, options);
  if (spec.na_note) {
    text(slide, spec.na_note, { x, y: y + h - 0.28, w, h: 0.28, fontSize: 12, color: COL.muted,
      italic: true });
  }
}

function legend(slide, names, colors, x, y, w) {
  const runs = names.flatMap((name, i) => [
    { text: "■ ", options: { color: colors[i % colors.length] } },
    { text: `${name}   `, options: { color: COL.ink, breakLine: i === 2 } },
  ]);
  slide.addText(runs, { x, y, w, h: 0.58, fontFace: FONT_BODY, fontSize: 13, margin: 0,
    valign: "middle", isTextBox: true, objectName: "Legend" });
}

function newSlide(s, section, boxFont = 15) {
  const slide = pres.addSlide({ masterName: LAYOUT, sectionTitle: section });
  title(slide, s);
  badge(slide);
  boxes(slide, s, boxFont);
  slide.addNotes(s.notes);
  return slide;
}

// ---------------------------------------------------------------- slide 1
function slide1(s) {
  const slide = newSlide(s, SECTIONS.main);
  const cl = claimsOf(s);
  const steps = s.visual.steps;
  caption(slide, "Журнал відбору ознак (238 → … → F)", M, Y0, 7.2);
  const bw = 1.5;
  const gap = (7.2 - steps.length * bw) / Math.max(steps.length - 1, 1);
  steps.forEach((id, i) => {
    const c = cl[id];
    const bx = M + i * (bw + gap);
    const ok = isOk(c);
    slide.addText(
      [
        { text: shortVal(c), options: { fontSize: 28, bold: true, color: ok ? COL.blue : COL.pending,
          breakLine: true } },
        { text: c.text, options: { fontSize: 12, color: COL.muted } },
      ],
      { shape: pres.shapes.ROUNDED_RECTANGLE, rectRadius: 0.08, x: bx, y: Y0 + 0.4, w: bw, h: 1.1,
        fill: { color: i === steps.length - 1 ? COL.tealTint : COL.blueTint },
        line: { color: i === steps.length - 1 ? COL.teal : COL.line, width: 1 },
        fontFace: FONT_BODY, align: "center", valign: "middle", margin: 4,
        objectName: `Selection step ${i + 1}` },
    );
    if (i < steps.length - 1) {
      slide.addShape(pres.shapes.RIGHT_ARROW, { x: bx + bw + gap / 2 - 0.12, y: Y0 + 0.83, w: 0.24,
        h: 0.24, fill: { color: COL.teal }, line: { color: COL.teal, width: 0 } });
    }
  });

  // plate strip: rows B..O as columns, plate columns 2..5 as rows
  const py = Y0 + 1.75;
  caption(slide, "Активна зона планшета 16×24: ряди B–O × колонки 2–5", M, py, 7.2);
  const rowsP = s.visual.plate_rows;
  const colsP = s.visual.plate_cols;
  const cw = 0.44;
  const ch = 0.3;
  const gx = M + 0.4;
  const gy = py + 0.4;
  rowsP.forEach((r, i) => {
    const color = r === "K" ? COL.muted : r === "O" ? COL.teal : r === "B" ? COL.blue : COL.ink;
    text(slide, r, { x: gx + i * cw, y: gy, w: cw, h: 0.26, fontSize: 13, bold: r === "O" || r === "K",
      align: "center", color });
  });
  colsP.forEach((c, j) => {
    text(slide, String(c), { x: M, y: gy + 0.3 + j * ch, w: 0.34, h: ch, fontSize: 12,
      color: COL.muted, align: "right", valign: "middle" });
    rowsP.forEach((r, i) => {
      const fill = r === "K" ? COL.white : r === "O" ? COL.teal : r === "B" ? COL.blue : "B9CCE4";
      slide.addShape(pres.shapes.RECTANGLE, { x: gx + i * cw + 0.03, y: gy + 0.3 + j * ch + 0.03,
        w: cw - 0.06, h: ch - 0.06, fill: { color: fill },
        line: { color: r === "K" ? COL.muted : fill, width: 0.75, dashType: r === "K" ? "dash" : "solid" } });
    });
  });
  const legendY = gy + 0.35 + colsP.length * ch;
  slide.addText(
    [
      { text: "■ ", options: { color: COL.blue } }, { text: "B — DMSO   " },
      { text: "■ ", options: { color: COL.teal } }, { text: "O — Cmpd 2 EC20   " },
      { text: "□ ", options: { color: COL.muted } }, { text: "K — немає ряду" },
    ],
    { x: M, y: legendY, w: 7.2, h: 0.3, fontFace: FONT_BODY, fontSize: 13, color: COL.ink,
      margin: 0, isTextBox: true },
  );
  const facts = ["s1.wells", "s1.conditions", "s1.signal"].map((id) => cl[id]);
  slide.addText(
    [
      { text: "Лунок: " },
      { text: `${facts[0].value}`, options: { bold: true, color: COL.blue } },
      { text: " · умов: " },
      { text: `${facts[1].value}`, options: { bold: true, color: COL.blue } },
      { text: " × 4 · контролі " },
      { text: cl["s1.controls"].value.split(": ")[1] || cl["s1.controls"].value,
        options: { bold: true, color: COL.blue } },
      { text: " · signal: ", options: { breakLine: false } },
      { text: shortVal(facts[2]), options: { bold: isOk(facts[2]), color: valueColor(facts[2]),
        italic: !isOk(facts[2]) } },
    ],
    { x: M, y: legendY + 0.38, w: 7.2, h: 0.36, fontFace: FONT_BODY, fontSize: 15, color: COL.ink,
      margin: 0, isTextBox: true, valign: "middle" },
  );

  // O example card
  const cx = 8.05;
  const cwid = W - M - cx;
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: cx, y: Y0, w: cwid, h: 4.4, rectRadius: 0.08,
    fill: { color: COL.tealTint }, line: { color: COL.teal, width: 1 }, objectName: "O example card" });
  text(slide, "Приклад: ряд O · Cmpd 2 EC20", { x: cx + 0.25, y: Y0 + 0.15, w: cwid - 0.5, h: 0.4,
    fontSize: 18, bold: true, color: "0E6E6B" });
  if (template) {
    text(slide, data.template_frame, { x: cx + 0.25, y: Y0 + 0.55, w: cwid - 0.5, h: 0.3, fontSize: 13,
      italic: true, color: COL.pending });
  }
  const big = [["s1.o_rms", "RMS"], ["s1.o_r", "median_r"]];
  big.forEach(([id, label], i) => {
    const c = cl[id];
    const ok = isOk(c);
    slide.addText(
      [
        { text: shortVal(c), options: { fontSize: 40, bold: true, color: ok ? COL.blue : COL.pending,
          breakLine: true } },
        { text: label, options: { fontSize: 14, color: COL.muted } },
      ],
      { x: cx + 0.25 + i * ((cwid - 0.5) / 2), y: Y0 + 0.65, w: (cwid - 0.5) / 2, h: 1.2,
        fontFace: FONT_BODY, margin: 0, valign: "middle", isTextBox: true },
    );
  });
  const rows = ["s1.o_signal", "s1.o_pct", "s1.o_cv", "s1.dmso_rms"];
  rows.forEach((id, i) => {
    const c = cl[id];
    const ry = Y0 + 2.0 + i * 0.58;
    text(slide, c.text, { x: cx + 0.25, y: ry, w: 2.0, h: 0.5, fontSize: 15, color: COL.muted,
      valign: "middle" });
    text(slide, c.value, { x: cx + 2.25, y: ry, w: cwid - 2.5, h: 0.5, fontSize: 16,
      bold: isOk(c), italic: !isOk(c), color: valueColor(c), valign: "middle" });
  });
}

// ---------------------------------------------------------------- slide 2
function slide2(s) {
  const slide = newSlide(s, SECTIONS.main);
  const cl = claimsOf(s);
  const [rms, pct] = s.visual.charts;
  const cw = (CW - 0.35) / 2;
  chart(slide, rms, cl, { x: M, y: Y0, w: cw, h: 2.95 }, { colors: EC_COLORS, format: "0.0" });
  chart(slide, pct, cl, { x: M + cw + 0.35, y: Y0, w: cw, h: 2.95 }, { colors: EC_COLORS, format: "0" });
  table(slide, s.visual.table, cl, { x: M, y: Y0 + 3.08, w: CW, colW: [2.1, 2.75, 2.75, 2.5, 2.23],
    rowH: 0.29, fontSize: 14 });
}

// ---------------------------------------------------------------- slide 3
function slide3(s) {
  const slide = newSlide(s, SECTIONS.main);
  const cl = claimsOf(s);
  const [channels] = s.visual.charts;
  chart(slide, channels, cl, { x: M, y: Y0, w: 4.9, h: 4.38 }, "stacked");
  const rx = 5.7;
  const rw = W - M - rx;
  caption(slide, "Провідна ознака за |z| (rank 1)", rx, Y0, rw);
  table(slide, s.visual.drivers, cl, { x: rx, y: Y0 + 0.33, w: rw, colW: [1.25, 4.03, 0.85, 1.0],
    rowH: 0.3, fontSize: 14, colFont: { 1: 12 } });
  const oy = Y0 + 2.0;
  caption(slide, "Перетин топ-K ознак (Jaccard) і однакові знаки", rx, oy, rw);
  table(slide, s.visual.overlap, cl, { x: rx, y: oy + 0.33, w: rw, colW: [2.53, 1.3, 1.3, 2.0],
    rowH: 0.28, fontSize: 14 });
}

// ---------------------------------------------------------------- slide 4
function slide4(s) {
  const slide = newSlide(s, SECTIONS.main);
  const cl = claimsOf(s);
  const gw = 7.6;
  table(slide, s.visual.grid, cl, { x: M, y: Y0, w: gw, colW: [1.75, 1.95, 1.95, 1.95], rowH: 0.33,
    fontSize: 13, toneFill: true });
  const rx = M + gw + 0.35;
  const rw = W - M - rx;
  const cardW = (rw - 0.3) / 3;
  const methods = [["count", "count"], ["full", "full"], ["no_counts", "no_counts"]];
  methods.forEach(([m, label], i) => {
    const c = cl[`s4.correct.${m}`];
    const ok = isOk(c);
    const wrong = cl[`s4.wrong.${m}`];
    const abst = cl[`s4.abstain.${m}`];
    const tail = ok ? `помилки ${wrong.value.split("/")[0]} · відмови ${abst.value.split("/")[0]}`
      : "";
    slide.addText(
      [
        { text: label, options: { fontSize: 14, bold: true, color: "0E6E6B", breakLine: true } },
        { text: shortVal(c), options: { fontSize: 30, bold: true, color: ok ? COL.blue : COL.pending,
          breakLine: true } },
        { text: ok ? "вірно" : " ", options: { fontSize: 13, color: COL.muted, breakLine: true } },
        { text: tail, options: { fontSize: 12, color: COL.muted } },
      ],
      { shape: pres.shapes.ROUNDED_RECTANGLE, rectRadius: 0.08, x: rx + i * (cardW + 0.15), y: Y0,
        w: cardW, h: 1.65, fill: { color: COL.blueTint }, line: { color: COL.line, width: 1 },
        fontFace: FONT_BODY, align: "center", valign: "middle", margin: 4,
        objectName: `Method ${m}` },
    );
  });
  const chance = cl["s4.chance"];
  text(slide, `Рівноймовірний вибір: ${chance.value}`, { x: rx, y: Y0 + 1.75,
    w: rw, h: 0.32, fontSize: 14, color: COL.muted, valign: "middle" });
  caption(slide, "Стійкість: без однієї лунки DMSO (з 4)", rx, Y0 + 2.15, rw);
  table(slide, s.visual.sensitivity, cl, { x: rx, y: Y0 + 2.5, w: rw, colW: [1.2, 1.25, 1.0, 0.93],
    rowH: 0.3, fontSize: 13 });
  const na = cl["s4.sens_na"];
  text(slide, `Перерахунків RMS з NA: ${na.value}`, { x: rx, y: Y0 + 4.1, w: rw, h: 0.3, fontSize: 13,
    color: valueColor(na), italic: !isOk(na), valign: "middle" });
}

// ---------------------------------------------------------------- slide 5
function slide5(s) {
  const slide = newSlide(s, SECTIONS.bonus, s.visual.v4 ? 11 : 12.5);
  const cl = claimsOf(s);
  const V = s.visual;
  const hasV4 = Boolean(V.v4);
  const lw = 4.3;
  // ---- left: the experiment, what changed, how many cells
  caption(slide, "Експеримент X · блок H14–L17", M, Y0, lw);
  const f = cl["s5.features"];
  slide.addText(
    [
      { text: "9 лунок X", options: { bold: true, color: COL.blue } },
      { text: " (3 EC × 3) · " },
      { text: "11 DMSO", options: { bold: true, color: COL.blue } },
      { text: " · " },
      { text: f.value, options: { bold: true, color: COL.blue } },
      { text: " вимірів" },
    ],
    { x: M, y: Y0 + 0.32, w: lw, h: 0.34, fontFace: FONT_BODY, fontSize: 13, color: COL.ink,
      margin: 0, isTextBox: true, valign: "middle" },
  );
  caption(slide, "Головні зміни при EC80", M, Y0 + 0.72, lw);
  V.effects.forEach((e, i) => {
    const c = cl[e.claim];
    const o = cl[e.outside];
    const ok = isOk(c);
    const up = ok && typeof c.raw === "number" ? c.raw > 0 : null;
    const ry = Y0 + 1.1 + i * 0.5;
    text(slide, up === null ? "·" : up ? "↑" : "↓", { x: M, y: ry, w: 0.3, h: 0.46, fontSize: 20, bold: true,
      color: up ? "B5452B" : "1F4E8C", align: "center", valign: "middle" });
    text(slide, e.label, { x: M + 0.35, y: ry, w: 1.75, h: 0.46, fontSize: 13, valign: "middle" });
    text(slide, shortVal(c), { x: M + 2.1, y: ry, w: 1.0, h: 0.46, fontSize: 18, bold: true,
      color: ok ? COL.blue : COL.pending, align: "right", valign: "middle" });
    text(slide, `${shortVal(o)} поза DMSO`, { x: M + 3.15, y: ry, w: 1.15, h: 0.46, fontSize: 11,
      color: COL.muted, align: "right", valign: "middle" });
  });
  if (hasV4) {
    text(slide, cl[V.v4.organelles].value, {
      x: M, y: Y0 + 2.58, w: lw, h: 0.34, fontSize: 9.0, bold: true,
      color: "0E6E6B", fill: { color: COL.tealTint },
      valign: "middle", margin: [2, 6, 2, 6], objectName: "V4Organelles",
    });
    chart(slide, V.charts[0], cl, { x: M, y: Y0 + 2.96, w: lw, h: 1.49 },
      { colors: [X_COLORS[0]], format: "0", legend: false, min: 0, max: 120 });
  } else {
    chart(slide, V.charts[0], cl, { x: M, y: Y0 + 2.7, w: lw, h: 1.75 },
      { colors: [X_COLORS[0]], format: "0", legend: false, min: 0, max: 120 });
  }

  // ---- right: five classes, sources apart
  const rx = M + lw + 0.3;
  const rw = W - M - rx;
  caption(slide, "П'ять класів: референсні лунки з трьома змінами X одночасно (n/N)", rx, Y0, rw);
  const cols = [2.75, 1.4, 1.4, 1.15, rw - 6.7]; // class, LINCS, JUMP, compounds, position
  const xs = cols.reduce((acc, w) => (acc.push(acc[acc.length - 1] + w), acc), [rx]);
  const hy = Y0 + 0.36;
  slide.addShape(pres.shapes.RECTANGLE, { x: rx, y: hy, w: rw, h: 0.3, fill: { color: COL.blue },
    line: { color: COL.blue, width: 0 } });
  ["Клас", "LINCS · лунки", "JUMP · лунки", "Сполуки 2/3", "Позиція"].forEach((h, j) => {
    text(slide, h, { x: xs[j] + 0.06, y: hy, w: cols[j] - 0.08, h: 0.3, fontSize: 11, bold: true,
      color: COL.white, valign: "middle" });
  });
  V.classes.rows.forEach((r, i) => {
    const ry = hy + 0.32 + i * 0.43;
    const lead = V.lead_shown && r.class === V.lead;
    slide.addShape(pres.shapes.RECTANGLE, { x: rx, y: ry, w: rw, h: 0.41,
      fill: { color: lead ? COL.blueTint : COL.white }, line: { color: COL.line, width: 0.75 } });
    text(slide, r.label, { x: xs[0] + 0.06, y: ry, w: cols[0] - 0.08, h: 0.41, fontSize: 11, bold: lead,
      valign: "middle" });
    for (const [j, source] of [[1, "LINCS"], [2, "JUMP"]]) {
      const c = cl[r.well[source]];
      const ok = isOk(c);
      text(slide, shortVal(c), { x: xs[j] + 0.06, y: ry, w: 0.72, h: 0.41, fontSize: 13, bold: true,
        color: ok ? COL.ink : COL.pending, valign: "middle" });
      const bx = xs[j] + 0.8;
      const bw = cols[j] - 0.9;
      slide.addShape(pres.shapes.RECTANGLE, { x: bx, y: ry + 0.155, w: bw, h: 0.1, fill: { color: "E3E8EE" },
        line: { color: "E3E8EE", width: 0 } });
      if (ok && typeof c.raw === "number" && c.raw > 0) {
        slide.addShape(pres.shapes.RECTANGLE, { x: bx, y: ry + 0.155, w: bw * c.raw, h: 0.1,
          fill: { color: COL.teal }, line: { color: COL.teal, width: 0 } });
      }
    }
    const a = cl[r.comp.LINCS];
    const b = cl[r.comp.JUMP];
    text(slide, `${shortVal(a)} · ${shortVal(b)}`, { x: xs[3] + 0.06, y: ry, w: cols[3] - 0.08, h: 0.41,
      fontSize: 12, valign: "middle" });
    const st = cl[r.stance];
    text(slide, shortVal(st), { x: xs[4] + 0.04, y: ry, w: cols[4] - 0.05, h: 0.41, fontSize: 10,
      bold: lead, color: lead ? COL.blue : COL.muted, valign: "middle" });
  });
  const cy = hy + 0.32 + V.classes.rows.length * 0.43 + 0.1;
  const ch = Y0 + 4.45 - cy;
  const cw = (rw - 0.25) / 2;
  // alternative card
  const alt = V.alternative;
  const altClaim = cl[alt.claim];
  const altRow = V.classes.rows.find((r) => r.class === alt.class);
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: rx, y: cy, w: cw, h: ch, rectRadius: 0.06,
    fill: { color: COL.grey }, line: { color: COL.line, width: 1 } });
  const altLines = hasV4
    ? [
      { text: "Підгрупи й альтернативи (v4)", options: { bold: true, color: "0E6E6B", fontSize: 12, breakLine: true } },
      { text: `Головна альтернатива: ${V.alternative.class} · Aurora (PLK1 суперечить)`, options: { bold: true, fontSize: 10, breakLine: true } },
      { text: cl[V.v4.convergent_excl].value, options: { fontSize: 9.5, breakLine: true } },
      { text: cl[V.v4.unresolved_subs].value, options: { fontSize: 9.5, breakLine: true } },
      { text: "Найближчі за амплітудою: everolimus/temsirolimus (E), entinostat (B)", options: { fontSize: 9, color: COL.muted } },
    ]
    : [
      { text: "Головна альтернатива", options: { bold: true, color: "0E6E6B", fontSize: 13, breakLine: true } },
      { text: shortVal(altClaim), options: { bold: isOk(altClaim), fontSize: 12, breakLine: true } },
    ];
  if (!hasV4 && altRow) {
    altLines.push({ text: `Лунки: LINCS ${shortVal(cl[altRow.well.LINCS])} · JUMP ${shortVal(cl[altRow.well.JUMP])}`,
      options: { fontSize: 11, breakLine: true } });
    altLines.push({ text: `Сполуки 2/3: ${shortVal(cl[altRow.comp.LINCS])} · ${shortVal(cl[altRow.comp.JUMP])}`,
      options: { fontSize: 11, breakLine: true } });
  }
  const nm = cl[`s5.mag.${V.nearest}`];
  const nr = cl[`s5.magref.${V.nearest}`];
  const lm = cl[`s5.mag.${V.lead}`];
  if (!hasV4 && nm && nr && lm && V.lead_shown) {
    altLines.push({ text: `За розміром змін найближчий клас ${V.nearest} (${shortVal(nr)}): відстань ${shortVal(nm)} проти ${shortVal(lm)} у ${V.lead_shown ? V.lead : "провідному"}`,
      options: { fontSize: 10, color: COL.muted } });
  }
  slide.addText(altLines, { x: rx + 0.1, y: cy + 0.04, w: cw - 0.2, h: ch - 0.08, fontFace: FONT_BODY,
    color: COL.ink, margin: 0, valign: "top", isTextBox: true, objectName: "Alternative" });
  // limits card
  const lx = rx + cw + 0.25;
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: lx, y: cy, w: cw, h: ch, rectRadius: 0.06,
    fill: { color: COL.tealTint }, line: { color: COL.teal, width: 1 } });
  const comp = cl[V.compounds];
  const names = comp && isOk(comp) ? comp.value.split(": ").slice(1).join(": ") : "—";
  const dc = cl[V.limits.disc[0]];
  const db = cl[V.limits.disc[1]];
  const basisLines = hasV4
    ? [
      { text: "Основа C і аудит FER (160 планш. LINCS)", options: { bold: true, color: "0E6E6B", fontSize: 12, breakLine: true } },
      { text: cl[V.v4.c_window].value, options: { fontSize: 9.5, breakLine: true } },
      { text: cl[V.v4.fer_guard].value, options: { fontSize: 9.5, breakLine: true } },
      { text: cl[V.v4.density_caveat].value, options: { fontSize: 9.5, breakLine: true } },
      { text: `Знаки v3: ${shortVal(dc)} (база ${shortVal(db)}) · частка ≠ ймовірність`, options: { fontSize: 9, color: COL.muted, bold: true } },
    ]
    : [
      { text: V.lead_shown ? `Основа класу ${V.lead}` : "Основа провідного класу", options: { bold: true, color: "0E6E6B", fontSize: 13, breakLine: true } },
      { text: `${names}: лунки й дози залежні`, options: { fontSize: 11, breakLine: true } },
      { text: `Вірні прогнози для пар «сполука × джерело»: ${shortVal(dc)}, базова лінія ${shortVal(db)}`,
        options: { fontSize: 11, breakLine: true } },
      { text: "Частка лунок — не ймовірність класу", options: { fontSize: 10, color: COL.muted, bold: true } },
    ];
  slide.addText(
    basisLines,
    { x: lx + 0.1, y: cy + 0.04, w: cw - 0.2, h: ch - 0.08, fontFace: FONT_BODY, color: COL.ink, margin: 0,
      valign: "top", isTextBox: true, objectName: "Basis" },
  );
}

// ---------------------------------------------------------------- build
const SECTIONS = { main: "Основна задача 4T1", bonus: "Бонус X · MDA-MB-231" };
const builders = [slide1, slide2, slide3, slide4, slide5];
if (![4, 5].includes(data.slides.length)) {
  throw new Error(`expected 4 or 5 slides, got ${data.slides.length}`);
}
pres.addSection({ title: SECTIONS.main });
data.slides.slice(0, 4).forEach((s, i) => builders[i](s));
if (data.slides.length === 5) {
  pres.addSection({ title: SECTIONS.bonus });
  builders[4](data.slides[4]);
}

// pptxgenjs 4.0.1 writes the chart workbook table as ref="A1:B4'" (stray quote).
// PowerPoint tolerates it, Keynote silently drops every chart. Repair the
// embedded workbooks and drop folder entries from the ZIP.
// Rebuild a ZIP from file entries only (no folder entries), mapping contents.
async function rezip(zip, transform) {
  const out = new JSZip();
  for (const [name, entry] of Object.entries(zip.files)) {
    if (entry.dir) continue;
    const data = await entry.async("nodebuffer");
    out.file(name, await transform(name, data), { createFolders: false });
  }
  return out;
}
async function repair(buffer) {
  const deck = await rezip(await JSZip.loadAsync(buffer), async (name, data) => {
    if (!/^ppt\/embeddings\/.+\.xlsx$/.test(name)) return data;
    const book = await rezip(await JSZip.loadAsync(data), async (part, bytes) =>
      /^xl\/tables\/.+\.xml$/.test(part)
        ? Buffer.from(bytes.toString("utf-8").replace(/ref="([A-Z0-9:]+)'"/g, 'ref="$1"'), "utf-8")
        : bytes);
    return book.generateAsync({ type: "nodebuffer", compression: "DEFLATE" });
  });
  return deck.generateAsync({ type: "nodebuffer", compression: "DEFLATE",
    mimeType: "application/vnd.openxmlformats-officedocument.presentationml.presentation" });
}
const raw = await pres.write({ outputType: "nodebuffer" });
const out = resolve(args.out);
writeFileSync(out, await repair(raw));
console.log(out);
