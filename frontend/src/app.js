/* Enamine offline dashboard. Displays precomputed values only: no statistics here. */
(function () {
  "use strict";

  var D = JSON.parse(document.getElementById("enamine-data").textContent);
  var SVGNS = "http://www.w3.org/2000/svg";
  var METHODS = ["count", "full", "no_counts"];
  var ECS = ["EC20", "EC50", "EC90"];
  var CHANNELS = [
    { id: "wv1", name: "DNA", what: "ядро, ДНК" },
    { id: "wv2", name: "ER", what: "ендоплазматичний ретикулум" },
    { id: "wv3", name: "RNA", what: "ядерця, РНК цитоплазми" },
    { id: "wv4", name: "AGP", what: "мембрана, Гольджі, актин" },
    { id: "wv5", name: "Mito", what: "мітохондрії" }
  ];
  var CLASS_NAMES = {
    A: "Антимітотичні, динаміка мікротрубочок",
    B: "Епігенетичні, HDAC",
    C: "Пошкодження ДНК, топоізомерази",
    D: "Мітотичні кінази Aurora / PLK",
    E: "Синтез білка і mTOR"
  };
  var VIEWS = [
    { id: "overview", title: "Огляд" },
    { id: "explorer", title: "Профіль сполуки" },
    { id: "compare", title: "Порівняння" },
    { id: "challenge", title: "Розрізнюваність" },
    { id: "validation", title: "Стійкість" },
    { id: "bonus", title: "Бонус X" }
  ];

  var compounds = D.compounds;
  var compLabel = {};
  compounds.forEach(function (c) { compLabel[c.id] = c.label; });
  compLabel.dmso = "DMSO";
  var condById = {};
  D.conditions.forEach(function (c) { condById[c.condition_id] = c; });
  var hasAnalysis = D.analysis_status !== "absent";

  var OMITS = ["B02", "B03", "B04", "B05"];
  var state = {
    view: "overview",
    ov: { well: "O02" },
    ex: { compound: "piperine", ec: "EC50", channel: "all" },
    cmp: { a: "piperine", b: "cmpd1", ec: "EC50", k: 10 },
    ch: { card: 1, open: false, data: null },
    val: { omit: "none", scale: "lin" },
    bo: {
      section: "summary", cell: null, well: null, scale: "z", dirEc: "EC80", edge: "applied", unit: "well", cutoff: "2/3",
      subPat: "triplet", sigma: "off", cpat: "triplet", ccls: "all", acls: null, rcls: null, magScenario: "all", magScale: 10, v4Slice: "LINCS_B2_U2OS_24H"
    }
  };

  // ---------------------------------------------------------------- helpers
  function h(tag, attrs) {
    var el = document.createElement(tag);
    setAttrs(el, attrs);
    for (var i = 2; i < arguments.length; i++) append(el, arguments[i]);
    return el;
  }
  function s(tag, attrs) {
    var el = document.createElementNS(SVGNS, tag);
    setAttrs(el, attrs);
    for (var i = 2; i < arguments.length; i++) append(el, arguments[i]);
    return el;
  }
  function setAttrs(el, attrs) {
    if (!attrs) return;
    Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (k === "text") el.textContent = v;
      else if (k === "class") el.setAttribute("class", v);
      else if (k === "style" && typeof v === "object") Object.keys(v).forEach(function (p) { el.style.setProperty(p, v[p]); });
      else if (k.slice(0, 2) === "on") el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? "" : v);
    });
  }
  function append(el, kid) {
    if (kid === null || kid === undefined || kid === false) return;
    if (Array.isArray(kid)) { kid.forEach(function (k) { append(el, k); }); return; }
    el.appendChild(typeof kid === "string" || typeof kid === "number" ? document.createTextNode(String(kid)) : kid);
  }
  function fmt(v, d, signed) {
    if (v === null || v === undefined) return null;
    if (d === undefined) d = 2;
    var t = Number(v).toLocaleString("uk-UA", { minimumFractionDigits: d, maximumFractionDigits: d });
    t = t.replace("-", "−");
    return signed && Number(v) > 0 ? "+" + t : t;
  }
  function val(v, d, suffix) {
    var t = fmt(v, d);
    if (t === null) return h("span", { class: "na", title: "Значення відсутнє, це не нуль" }, "немає");
    return h("span", { class: "nowrap" }, t + (suffix || ""));
  }
  function pct(v, d) { return val(v, d === undefined ? 1 : d, " %"); }
  function condLabel(cid) {
    var c = condById[cid];
    if (!c) return cid;
    return c.compound_id === "dmso" ? "DMSO (контроль)" : compLabel[c.compound_id] + " · " + c.ec;
  }
  // palette of the page: one accent, ink and grey steps (mirrors app.css tokens)
  var INK = "#0B2233", UP_RGB = [200, 69, 43], DOWN_RGB = [31, 111, 178], INK_RGB = [11, 34, 51];
  var EC_STEP = { EC20: "e20", EC50: "e50", EC90: "e90", EC80: "e90" };
  function viewHead(id, title, lead) {
    return h("div", { class: "view-head" }, h("h1", { text: title }), lead ? h("p", { class: "lead", text: lead }) : null);
  }
  // inline icons: shape carries the status, so no glyph depends on the font
  var ICONS = {
    full: [["circle", { class: "fl", cx: 6, cy: 6, r: 4.5 }]],
    half: [["circle", { class: "st", cx: 6, cy: 6, r: 4.2 }], ["path", { class: "fl", d: "M6 1.8 A4.2 4.2 0 0 0 6 10.2 Z" }]],
    none: [["circle", { class: "st", cx: 6, cy: 6, r: 4.2 }]],
    ok: [["path", { class: "st", d: "M2.4 6.4 L5 9 L9.6 3.4" }]],
    no: [["path", { class: "st", d: "M3 3 L9 9 M9 3 L3 9" }]],
    dash: [["path", { class: "st", d: "M2.5 6 H9.5" }]],
    save: [["path", { class: "st", d: "M6 1.5 V7.5 M3.4 5.2 L6 7.8 L8.6 5.2 M2 10.3 H10" }]],
    swap: [["path", { class: "st", d: "M1.5 4 H10 M7.8 1.8 L10 4 L7.8 6.2 M10.5 8.4 H2 M4.2 6.2 L2 8.4 L4.2 10.6" }]],
    full_screen: [["path", { class: "st", d: "M1.8 4.4 V1.8 H4.4 M7.6 1.8 H10.2 V4.4 M10.2 7.6 V10.2 H7.6 M4.4 10.2 H1.8 V7.6" }]]
  };
  function icon(name) {
    return s("svg", { class: "ic", viewBox: "0 0 12 12", "aria-hidden": "true", focusable: "false" },
      (ICONS[name] || []).map(function (p) { return s(p[0], p[1]); }));
  }
  var BADGE_ICON = {
    signal: "full", weak: "half", unknown: "none", complete: "full", incomplete: "half", correct: "ok", wrong: "no", abstain: "dash",
    "stance-leading": "full", "stance-main_alternative": "half", "stance-unresolved": "none", "stance-disfavoured": "none"
  };
  function badge(kind, text, title) {
    return h("span", { class: "badge b-" + kind, title: title || null }, BADGE_ICON[kind] ? icon(BADGE_ICON[kind]) : null, text);
  }
  // closing plaque of a section: what the numbers above do not allow to conclude
  function limit() {
    var p = h("p", { class: "fn", role: "note" }, h("b", { text: "Межа висновку. " }));
    for (var i = 0; i < arguments.length; i++) append(p, arguments[i]);
    return p;
  }
  // long reading instructions stay in the page but fold away
  function how() {
    var d = h("details", { class: "how" }, h("summary", { text: "Як читати" }));
    for (var i = 0; i < arguments.length; i++) if (arguments[i]) d.appendChild(h("p", null, arguments[i]));
    return d;
  }
  // hi: index of the highlighted card, or -1 when none is the main one
  function hero(items, cls, hi) {
    return h("div", { class: "kpis hero" + (cls ? " " + cls : "") }, items.map(function (k, i) { if (i === hi) k.classList.add("hi"); return k; }));
  }
  function gap() { return h("div", { class: "gap" }); }
  var SIGNAL_UK = { signal: "відтворюване", weak: "слабке", unknown: "невизначене" };
  // DMSO is the reference itself: its replicate correlation is not a test of reproducibility
  function signalBadge(sig, cid) {
    if (cid === "dmso") return badge("control", "контроль", "DMSO — контроль: відтворюваність ефекту для нього не оцінюють");
    return badge(sig, SIGNAL_UK[sig] || sig);
  }
  function statusBadge(st) {
    return badge(st, { correct: "правильно", wrong: "неправильно", abstain: "без відповіді" }[st] || st);
  }
  function stageBadge(b, long) {
    return badge(b.status, (long ? "етап: " : "етап: ") + (b.status === "complete" ? "повний" : "неповний"));
  }
  function feat(fid) { return D.features[fid] || { source_label: fid, object: "", channel: "", structure: "" }; }
  // ---- one dictionary of feature names for every tab: Ukrainian name first, the label from the data under it
  var OBJ_UK = { Nuclei: "ядро", Cells: "клітина", Organelles: "органели", "Organelles 1": "органели 1", "Organelles 2": "органели 2" };
  var MEAS_UK = {
    "Area": "Площа", "Bckg Intensity": "Інтенсивність фону", "Cell Count": "Число клітин", "Cell/Bckg Intensity": "Інтенсивність клітини до фону",
    "Cells with Org": "Клітини з органелами", "Chord Ratio": "Відношення хорд", "Compactness": "Компактність",
    "Cyto Intensity/Global Bckg": "Інтенсивність цитоплазми до загального фону", "Cyto/Bckg Intensity": "Інтенсивність цитоплазми до фону",
    "Diameter": "Діаметр", "Displacement": "Зміщення", "Elongation": "Видовженість", "Energy": "Енергія текстури", "Entropy": "Ентропія текстури",
    "Form Factor": "Коефіцієнт форми", "Global Bckg Intensity": "Інтенсивність загального фону", "Grey Level Non uniformity": "Неоднорідність рівнів сірого",
    "Gyration Radius": "Радіус інерції", "High Grey Level Run Emphasis": "Перевага світлих серій", "Intensity": "Середня інтенсивність",
    "Intensity CV": "Варіація інтенсивності", "Intensity SD": "Розкид інтенсивності", "Intensity Spreading": "Розподіл інтенсивності",
    "Intensity-Bckg": "Інтенсивність мінус фон", "Intensity/Global Bckg": "Інтенсивність до загального фону", "Kurtosis": "Ексцес інтенсивності",
    "Light Flux": "Світловий потік", "Low Grey Level Run Emphasis": "Перевага темних серій", "Major Axis": "Велика вісь", "Major Axis Angle": "Кут великої осі",
    "Max Intensity": "Максимальна інтенсивність", "Minor Axis": "Мала вісь", "Neighbor Count": "Число сусідів", "Nuc/Cell Area": "Площа ядра до площі клітини",
    "Nuc/Cyto Intensity": "Інтенсивність ядра до цитоплазми", "Nuclei Count": "Число ядер", "Org per Cell": "Органел на клітину",
    "Organelle/Bckg Intensity": "Інтенсивність органел до фону", "Organelle/Cyto Intensity": "Інтенсивність органел до цитоплазми", "Perimeter": "Периметр",
    "Run Length Non uniformity": "Неоднорідність довжин серій", "Skewness": "Асиметрія інтенсивності", "Spacing": "Відстань між об'єктами",
    "Total Area": "Сумарна площа", "Total Intensity": "Сумарна інтенсивність", "Total Intensity-Bckg": "Сумарна інтенсивність мінус фон",
    "cg X": "Центр мас, X", "cg Y": "Центр мас, Y", "Average Fiber Length": "Середня довжина волокон"
  };
  var PART_UK = { Cell: "уся клітина", Cyto: "цитоплазма" };
  var CHANNEL_UK = {};
  CHANNELS.forEach(function (c) { CHANNEL_UK[c.id] = c.name; });
  // "Nuclei Grey Level Non uniformity wv1" -> "Неоднорідність рівнів сірого · ядро · DNA"; an unknown label is returned as it is
  function labelUk(label, channels) {
    var m = /^(Organelles \d|Nuclei|Cells|Organelles)\s+(.*?)(?:\s*\((Cell|Cyto)\))?(?:\s+(wv\d))?$/.exec(String(label || ""));
    if (!m || !MEAS_UK[m[2]]) return String(label || "");
    var ch = m[4] ? ((channels || CHANNEL_UK)[m[4]] || "канал " + m[4].slice(2)) : null;
    return MEAS_UK[m[2]] + (m[3] ? " (" + PART_UK[m[3]] + ")" : "") + " · " + OBJ_UK[m[1]] + (ch ? " · " + ch : "");
  }
  function featUk(fid) { return labelUk(feat(fid).source_label); }
  // two lines for a table cell: the Ukrainian name and, under it, the label of the data in small mono
  function featCell(uk, orig) {
    return [h("div", { class: "fname", text: uk }), orig && orig !== uk ? h("div", { class: "forig", lang: "en", text: orig }) : null];
  }
  // the same two lines inside an SVG row, right-aligned at x
  function svgFeat(svg, x, y, uk, orig, max) {
    svg.appendChild(s("text", { class: "fname", x: x, y: y, "text-anchor": "end" }, truncate(uk, max || 46)));
    if (orig && orig !== uk) svg.appendChild(s("text", { class: "forig", x: x, y: y + 16, "text-anchor": "end", lang: "en" }, truncate(orig, (max || 46) + 4)));
  }
  function seg(label, options, current, onPick, opts) {
    opts = opts || {};
    var group = h("div", { class: "seg", role: "radiogroup", "aria-label": label });
    options.forEach(function (o) {
      var checked = o.value === current;
      var b = h("button", {
        type: "button", role: "radio", "aria-checked": checked ? "true" : "false",
        tabindex: checked ? "0" : "-1", disabled: o.disabled ? true : null, title: o.title || null,
        onclick: function () { if (!o.disabled) onPick(o.value); }
      }, o.label);
      b.dataset.value = String(o.value);
      group.appendChild(b);
    });
    group.addEventListener("keydown", function (e) {
      if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].indexOf(e.key) < 0) return;
      e.preventDefault();
      var enabled = options.filter(function (o) { return !o.disabled; });
      var i = enabled.findIndex(function (o) { return o.value === current; });
      var step = e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 1;
      var next = enabled[(i + step + enabled.length) % enabled.length];
      onPick(next.value);
      var btn = document.querySelector('[aria-label="' + label + '"] [data-value="' + String(next.value) + '"]');
      if (btn) btn.focus();
    });
    return h("div", { class: "control" }, h("span", { class: "label", id: opts.id || null }, label), group);
  }
  function card(title, extra) {
    var c = h("section", { class: "card" });
    var head = h("div", { class: "card-head" }, h("h2", { text: title }), extra || null);
    c.appendChild(head);
    for (var i = 2; i < arguments.length; i++) append(c, arguments[i]);
    return c;
  }
  function empty(title, text) {
    return h("div", { class: "empty", role: "status" }, h("h2", { text: title }), h("p", { text: text }));
  }
  function toast(msg) {
    var t = document.getElementById("toast");
    t.textContent = msg;
    t.classList.add("show");
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { t.classList.remove("show"); }, 2200);
  }
  function csvCell(v) {
    if (v === null || v === undefined) return "";
    var t = String(v);
    return /[",\n]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t;
  }
  function exportBtn(name, getRows) {
    return h("button", {
      type: "button", class: "btn export", title: "Зберегти таблицю файлом; порожнє поле означає, що значення немає",
      onclick: function () {
        var rows = getRows();
        var text = rows.map(function (r) { return r.map(csvCell).join(","); }).join("\n") + "\n";
        var blob = new Blob(["\ufeff" + text], { type: "text/csv;charset=utf-8" });
        var a = h("a", { href: URL.createObjectURL(blob), download: D.meta.run_id + "_" + name + ".csv" });
        document.body.appendChild(a);
        a.click();
        setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
        toast("Збережено " + a.download);
      }
    }, icon("save"), "Таблиця");
  }
  function svgExportBtn(name, getSvg) {
    return h("button", {
      type: "button", class: "btn export", title: "Зберегти рисунок файлом",
      onclick: function () {
        var svg = getSvg();
        if (!svg) return;
        var clone = svg.cloneNode(true);
        clone.setAttribute("xmlns", SVGNS);
        // styles live in the stylesheet: copy the computed ones so the exported picture matches the screen
        var src = svg.querySelectorAll("*"), dst = clone.querySelectorAll("*");
        var props = ["fill", "fill-opacity", "stroke", "stroke-width", "stroke-dasharray", "font-family", "font-size", "font-weight", "font-style", "opacity"];
        for (var i = 0; i < src.length && i < dst.length; i++) {
          if (src[i].tagName === "title" || src[i].closest("defs")) continue;
          var cs = getComputedStyle(src[i]);
          for (var k = 0; k < props.length; k++) dst[i].style.setProperty(props[k], cs.getPropertyValue(props[k]));
        }
        var vb = svg.viewBox.baseVal;
        var scale = 2;
        var styles = getComputedStyle(document.documentElement);
        var xml = new XMLSerializer().serializeToString(clone).replace(/var\(--([a-z0-9-]+)\)/g, function (m, n) {
          return styles.getPropertyValue("--" + n).trim() || "#9FACB7";
        });
        var img = new Image();
        img.onload = function () {
          var cv = document.createElement("canvas");
          cv.width = vb.width * scale; cv.height = vb.height * scale;
          var ctx = cv.getContext("2d");
          ctx.fillStyle = "#FFFFFF"; ctx.fillRect(0, 0, cv.width, cv.height);
          ctx.drawImage(img, 0, 0, cv.width, cv.height);
          try {
            cv.toBlob(function (b) {
              var a = h("a", { href: URL.createObjectURL(b), download: D.meta.run_id + "_" + name + ".png" });
              document.body.appendChild(a); a.click();
              setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
              toast("Збережено " + a.download);
            });
          } catch (err) { toast("Браузер заборонив експорт PNG у цьому режимі"); }
        };
        img.onerror = function () { toast("Не вдалося підготувати PNG"); };
        img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(xml);
      }
    }, icon("save"), "Рисунок");
  }
  // one monospace line at the bottom of a panel: where the numbers come from
  function srcLine() {
    var parts = [];
    for (var i = 0; i < arguments.length; i++) if (arguments[i]) parts.push(arguments[i]);
    return parts.length ? h("p", { class: "src", text: "Джерело: " + parts.join(" · ") }) : null;
  }
  // file notes stay as written, only long decimals are rounded for reading
  function roundNote(t) {
    var known = noteUk(t);
    if (known !== String(t || "")) return known;
    return String(t || "").replace(/(\d+\.\d{3,})/g, function (m) { return fmt(Number(m), 2); }).replace(/=/g, " = ").replace(/(\d)pp\b/g, "$1 п. п.");
  }
  var NOTE_UK = [
    [/^decision incomplete: classes without a counted contradiction remain unresolved$/, "рішення неповне: класи без ліченого протиріччя лишаються невирішеними"],
    [/^median_z and delta differ in sign: z is centred on the control mean, delta on the control median$/, "медіанний z і Δ мають різні знаки: z відраховано від середнього контролю, Δ — від медіани контролю"],
    [/^x001 and x005 identical in all scoped wells; not independent counters$/, "число ядер і число клітин збігаються в усіх лунках робочої області, тож це не два незалежні лічильники"],
    [/^X (up|down) at (EC\d+) \(delta (-?[\d.]+); replicates ([\d., -]+); (\d)\/(\d) on this side\) against references (.*)$/, function (m, d, ec, delta, reps, a, b, refs) {
      return "X " + (d === "up" ? "вище" : "нижче") + " DMSO на " + ec + " (Δ " + fmt(Number(delta), 1, true) + "; повтори " + reps.split(", ").map(function (x) { return fmt(Number(x), 1); }).join("; ") + "; " + a + " з " + b + " з цього боку), а в референсах: " + refSignUk(refs);
    }],
    [/^empty_intersection$/, "перетин порожній"],
    [/^zero_sd\s*[=:]\s*(.+)$/, function (m, list) { return "нульова SD контролю в ознаках: " + list.split("|").map(function (f) { return "«" + featUk(f.trim()) + "»"; }).join(", "); }],
    [/^undefined_score:constant_profile$/, "оцінку не визначено: профіль сталий"], [/^undefined_score$/, "оцінку не визначено"], [/^zero_dmso_mean$/, "нульове середнє DMSO"],
    [/^nearest_count_pair\s*=\s*(-?[\d.,]+)\s*(?:pp|п\. п\.)$/, function (m, v) { return "найближча за числом ядер пара умов, різниця " + fmt(Number(String(v).replace(",", ".")), 1) + " п. п."; }]
  ];
  function noteUk(t) {
    var x = String(t || "");
    for (var i = 0; i < NOTE_UK.length; i++) if (NOTE_UK[i][0].test(x)) return x.replace(NOTE_UK[i][0], NOTE_UK[i][1]);
    return x;
  }
  // "LINCS: HDAC=up; JUMP: HDAC=mixed" -> arrows and a word
  function refSignUk(t) { return String(t || "").replace(/\b(stabilizer|destabilizer|topoisomerase|translation)\b/g, function (m) { return subgroupUk(m); }).replace(/=up\b/g, " ↑").replace(/=down\b/g, " ↓").replace(/=mixed\b/g, " змішано").replace(/=flat\b/g, " без зміни"); }
  var TREND_UK = { nondecreasing: "не спадає з EC", nonincreasing: "не зростає з EC", peak: "максимум на середньому EC", flat: "без зміни" };
  function trendUk(t) { return TREND_UK[t] || t; }
  // sign by hue: above DMSO red (--up), below DMSO blue (--down); strength by tint
  function zColor(v, m) {
    if (v === null || v === undefined) return "url(#na-hatch)";
    var t = 0.7 * Math.min(1, Math.abs(v) / (m || 1)); // capped so ink text keeps >= 4.5:1 on every tint
    var to = v < 0 ? DOWN_RGB : UP_RGB;
    var c = [255, 255, 255].map(function (w, i) { return Math.round(w + (to[i] - w) * t); });
    return "rgb(" + c.join(",") + ")";
  }
  function hatchDefs() {
    return s("defs", null, s("pattern", { id: "na-hatch", width: 6, height: 6, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" },
      s("rect", { width: 6, height: 6, fill: "#F7F9FB" }), s("line", { x1: 0, y1: 0, x2: 0, y2: 6, stroke: "#D3DAE0", "stroke-width": 2.5 })));
  }
  function figure(name, caption) {
    var b64 = D.figures && D.figures[name];
    if (!b64) return null;
    return h("details", { class: "fig" }, h("summary", { text: "Статичний рисунок аналізу" }),
      h("img", { class: "figure-img", src: "data:image/png;base64," + b64, alt: caption }), srcLine("analysis/figures/" + name + ".png"));
  }

  // --------------------------------------------------------------- overview
  function selectedWell() {
    return D.plate.wells.find(function (x) { return x.well === state.ov.well; }) || D.plate.wells[0];
  }
  function goTo(view, sel) {
    return function () {
      if (view !== state.view) go(view);
      if (sel) { var el = document.querySelector(sel); if (el) { el.scrollIntoView({ block: "start" }); el.focus(); } }
    };
  }
  // one answer of the task: the number, what it says, and the tab that shows it
  function answerCard(o) {
    return h("button", { type: "button", class: "ans" + (o.hi ? " hi" : ""), onclick: o.go },
      h("span", { class: "tag", text: o.tag }), h("span", { class: "v" }, o.value), h("span", { class: "l", text: o.text }),
      h("span", { class: "go" }, o.link, " →"));
  }
  function answers() {
    var X = D.derived || {}, out = [];
    var dose = D.dose || [];
    if (dose.length) {
      var up = dose.filter(function (d) { return d.trend === "nondecreasing"; });
      var other = dose.filter(function (d) { return d.trend !== "nondecreasing"; }).map(function (d) { return "у " + compLabel[d.compound] + " " + trendUk(d.trend); });
      out.push(answerCard({ tag: "Доза", value: up.length + " з " + dose.length, text: "сполук: RMS профілю не спадає з EC" + (other.length ? "; " + other.join(", ") : ""), link: "Профіль сполуки", go: goTo("explorer") }));
    }
    if (X.shared) {
      var sh = X.shared;
      out.push(answerCard({ tag: "Структури", value: sh.n_pairs + " з " + sh.of, text: "пар сполук мають ті самі три ознаки серед п'яти провідних · " + ECS.map(function (e) { return e + ": " + sh.by_ec[e][0] + " з " + sh.by_ec[e][1]; }).join(", "), link: "Порівняння", go: goTo("compare") }));
    }
    if (X.methods) {
      var mm = X.methods.methods;
      out.push(answerCard({ tag: "Розрізнюваність", hi: true, value: correctRange(mm) + " з " + mm.count.total, text: "правильних назв сполуки на відкладеному рівні EC у трьох методів; вгадування навмання дає в середньому " + CHANCE, link: "Розрізнюваність", go: goTo("challenge") }));
    }
    var cr = X.count_rms;
    if (cr && cr.pearson !== null) {
      out.push(answerCard({ tag: "Зв'язок із числом ядер", value: "r = " + fmt(cr.pearson, 2), text: "RMS профілю проти % ядер від DMSO, Пірсон; Спірмен " + fmt(cr.spearman, 2) + " · " + cr.n + " умов", link: "Розсіювання нижче", go: goTo("overview", "#scatter-card") }));
    }
    return out.length ? h("div", { class: "answers n" + out.length }, out) : null;
  }
  // "3–4": the span of correct answers over the three methods
  function correctRange(mm) {
    var v = METHODS.map(function (m) { return mm[m].correct; });
    var lo = Math.min.apply(null, v), hi = Math.max.apply(null, v);
    return lo === hi ? String(lo) : lo + "–" + hi;
  }
  // one sentence about DMSO well B02, shared by the overview and the stability view
  function b02Sentence() {
    var X = D.derived || {}, e = X.edge, sh = X.sens_shift;
    var d0 = e && e.rows.find(function (r) { return r.condition_id === "dmso"; });
    if (!d0 || d0.ratio === null || !sh || sh.largest_well !== "B02") return null;
    return "У контрольній лунці B02 на " + fmt((1 - d0.ratio) * 100, 0) + " % менше ядер, ніж у медіані трьох інших лунок DMSO, і саме її вилучення найбільше зсуває RMS: у " + sh.largest_n + " з " + sh.n_conditions + " умов, щонайбільше у " + fmt(sh.max_ratio, 1) + " раза.";
  }
  function qualityStrip() {
    var dmso = condById.dmso, steps = D.selection_steps || [];
    var treated = D.conditions.filter(function (c) { return c.compound_id !== "dmso"; });
    var nSig = treated.filter(function (c) { return c.signal === "signal"; }).length;
    var weak = treated.filter(function (c) { return c.signal === "weak"; });
    var weakEc = weak.length && weak.every(function (c) { return c.ec === weak[0].ec; }) ? " (усі " + weak[0].ec + ")" : "";
    function q(v, l) { return h("span", { class: "q" }, h("b", null, v), " ", l); }
    var items = [
      q(fmt(D.plate.wells.length, 0), "активні лунки, планшет 16 × 24"),
      q(fmt(D.conditions.length, 0), "умов" + (dmso ? " по " + dmso.n_wells + " лунки" : "")),
      q(fmt(D.n_features, 0), "ознак після відбору" + (steps.length ? " (" + steps.map(function (x) { return fmt(x, 0); }).join(" → ") + ")" : "")),
      q(nSig + " з " + treated.length, "умов відтворювані, слабких " + weak.length + weakEc)
    ];
    if (dmso && dmso.rms !== null) items.push(q(fmt(dmso.rms, 2), "RMS контролю DMSO — малий за побудовою: z центровано за цими ж лунками"));
    var e = (D.derived || {}).edge, edge = null;
    if (e && e.n_conditions) {
      var d0 = e.rows.find(function (r) { return r.condition_id === "dmso"; });
      edge = h("p", { class: "edge" }, h("b", { text: "Крайовий ефект. " }),
        "У колонці 2 ядер менше, ніж медіана колонок 3–5, у " + e.n_lower + " з " + e.n_conditions + " умов (медіана відношення " + fmt(e.median_ratio, 2) + "); найменше з чотирьох лунок — у " + e.n_lowest + " з " + e.n_conditions + ", при випадковому порядку очікується близько " + fmt(e.n_conditions / 4, 0) + ". " + (b02Sentence() || ""),
        h("span", { class: "srcin", text: " Джерело: " + e.source + ((D.derived || {}).sens_shift ? ", analysis/sensitivity.csv" : "") }));
    }
    return h("section", { class: "qstrip", "aria-label": "Якість даних" }, h("h2", { text: "Якість даних" }), h("div", { class: "qs" }, items), edge);
  }
  function renderOverview(root) {
    root.appendChild(viewHead("overview", "4T1: що показав планшет",
      "Силу ефекту міряємо через RMS: це середньоквадратичне відхилення всіх " + D.n_features + " відібраних ознак від контролю DMSO в одиницях його SD — одне число на умову, яке не залежить від того, яка саме ознака змінилась."));
    append(root, answers());
    root.appendChild(qualityStrip());
    var cur = selectedWell().condition_id;
    root.appendChild(h("div", { class: "grid cols-2e" },
      card("RMS профілю, SD контролю", ecLegend(),
        ecBars({ label: "RMS за умовами", get: function (c) { return c.rms; }, digits: 1, hi: cur })),
      card("Ядер, % від DMSO", ecLegend(),
        ecBars({ label: "Число ядер у відсотках від DMSO за умовами", get: function (c) { return c.count_pct_dmso; }, digits: 0, hi: cur, ref: 100, refLabel: "100 % = рівень DMSO" }))));
    root.appendChild(gap());
    var grid = h("div", { class: "grid cols-2" });
    var plateCard = card("Карта лунок", h("div", { class: "row" }, h("span", { class: "muted small", text: "ліворуч від ряду: умова · стрілки рухають вибір" }), svgExportBtn("plate", function () { return document.querySelector(".plate"); })));
    plateCard.appendChild(h("div", { class: "plate-wrap" }, plateSvg()));
    plateCard.appendChild(legend());
    var wd = wellDetail();
    grid.appendChild(plateCard);
    grid.appendChild(wd[0]);
    root.appendChild(grid);
    root.appendChild(gap());
    var rowC = h("div", { class: "grid cols-2e" });
    append(rowC, scatterCard());
    rowC.appendChild(wd[1]);
    root.appendChild(rowC);
    root.appendChild(gap());
    root.appendChild(conditionsTable());
    root.appendChild(limit("Один планшет, чотири технічні повтори на умову. Число ядер — для однієї лунки, відтворюваність і RMS — для всієї умови. Слабкі умови не видалено."));
  }
  function ecLegend() {
    return h("div", { class: "legend inline" }, ECS.map(function (e) { return h("span", null, h("span", { class: "swatch sq " + EC_STEP[e] }), e); }));
  }
  // axis from zero with round ticks; the same rule for every bar chart of the page
  function niceAxis(max) {
    var step = [1, 2, 5, 10, 20, 25, 50, 100, 200, 500].find(function (x) { return max / x <= 4.5; }) || Math.pow(10, Math.ceil(Math.log10(max)));
    var top = Math.ceil(max * 1.08 / step) * step, ticks = [];
    for (var t = 0; t <= top + 1e-9; t += step) ticks.push(t);
    return { top: top, ticks: ticks };
  }
  // grouped bars: one group per compound, three EC levels in grey steps, Y axis with ticks.
  // Labels only where they matter: the extreme bar of a group, EC90 and the chosen condition.
  // Heights only scale values that are already in the data.
  function ecBars(o) {
    var conds = D.conditions.filter(function (c) { return c.compound_id !== "dmso"; });
    var max = Math.max.apply(null, conds.map(function (c) { return o.get(c) || 0; }).concat([o.ref || 0, 1e-9]));
    var ax = niceAxis(max);
    function at(v) { return (Math.max(0, v) / ax.top * 100) + "%"; }
    var said = [];
    var plot = h("div", { class: "yplot" }, ax.ticks.map(function (t) { return h("i", { class: "gl" + (t === 0 ? " base" : ""), style: { bottom: at(t) } }); }));
    if (o.ref) {
      plot.appendChild(h("i", { class: "ref", style: { bottom: at(o.ref) } }));
      plot.appendChild(h("span", { class: "reft", style: { bottom: at(o.ref) }, text: o.refLabel || fmt(o.ref, 0) }));
    }
    var groups = h("div", { class: "groups" }), names = h("div", { class: "xnames" });
    compounds.forEach(function (comp) {
      var cs = ECS.map(function (e) { return condById[comp.id + "_" + e.toLowerCase()] || null; });
      var vs = cs.map(function (c) { var v = c ? o.get(c) : null; return v === undefined ? null : v; });
      var known = vs.filter(function (v) { return v !== null; });
      var extreme = known.length ? (o.ref ? Math.min.apply(null, known) : Math.max.apply(null, known)) : null;
      var dim = o.focus && o.focus !== comp.id;
      var mp = h("div", { class: "mp" }), xl = h("div", { class: "xl" });
      ECS.forEach(function (e, i) {
        var c = cs[i], v = vs[i];
        var on = !!c && c.condition_id === o.hi;
        var show = v === null || on || v === extreme || i === ECS.length - 1;
        said.push(comp.label + " " + e + ": " + (v === null ? "немає" : fmt(v, o.digits)));
        mp.appendChild(h("div", { class: "bcol", title: comp.label + " · " + e + ": " + (fmt(v, 2) || "немає") },
          show ? h("span", { class: "val" + (v === null ? " na" : ""), style: { bottom: at(v || 0) }, text: v === null ? "немає" : fmt(v, o.digits) }) : null,
          h("i", { class: "bar " + EC_STEP[e] + (on ? " hi" : ""), style: { height: at(v || 0) } })));
        xl.appendChild(h("span", { class: on ? "hi" : null, text: e.slice(2) }));
      });
      groups.appendChild(h("div", { class: "bgrp" + (dim ? " dim" : "") }, mp));
      names.appendChild(h("div", { class: "bgrp" + (dim ? " dim" : "") }, xl, h("div", { class: "gname", text: comp.label })));
    });
    plot.appendChild(groups);
    return h("div", { class: "ybars", role: "img", "aria-label": o.label + ". " + said.join("; ") },
      h("div", { class: "yax", "aria-hidden": "true" }, ax.ticks.map(function (t) { return h("span", { style: { bottom: at(t) }, text: fmt(t, 0) }); })),
      plot, h("span"), names);
  }

  // text boxes of point labels must not sit on each other or on a point: try eight places around the point
  function placeLabels(pts, box) {
    var placed = [];
    function hits(a, b) { return a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1; }
    var spots = [[11, 5, "start"], [-11, 5, "end"], [0, -12, "middle"], [0, 24, "middle"], [10, -9, "start"], [-10, -9, "end"], [10, 20, "start"], [-10, 20, "end"],
      [0, -28, "middle"], [0, 40, "middle"], [16, -24, "start"], [-16, -24, "end"], [16, 36, "start"], [-16, 36, "end"], [30, 5, "start"], [-30, 5, "end"]];
    pts.forEach(function (p) {
      var w = p.text.length * 8.2, best = null;
      for (var i = 0; i < spots.length && !best; i++) {
        var sp = spots[i], x = p.x + sp[0], y = p.y + sp[1];
        var x0 = sp[2] === "start" ? x : sp[2] === "end" ? x - w : x - w / 2;
        var b = { x0: x0 - 2, x1: x0 + w + 2, y0: y - 14, y1: y + 4 };
        if (b.x0 < box.x0 || b.x1 > box.x1 || b.y0 < box.y0 || b.y1 > box.y1) continue;
        if (placed.some(function (q) { return hits(b, q); })) continue;
        if (pts.some(function (q) { return q !== p && hits(b, { x0: q.x - 8, x1: q.x + 8, y0: q.y - 8, y1: q.y + 8 }); })) continue;
        best = { x: x, y: y, anchor: sp[2], b: b };
      }
      if (!best) best = { x: p.x + 11, y: p.y + 5, anchor: "start", b: { x0: p.x, x1: p.x + w, y0: p.y - 14, y1: p.y + 4 } };
      placed.push(best.b);
      p.lab = best;
    });
  }
  function scatterCard() {
    var cr = (D.derived || {}).count_rms;
    var conds = D.conditions.filter(function (c) { return c.compound_id !== "dmso" && c.rms !== null && c.count_pct_dmso !== null; });
    if (!cr || conds.length < 3) return null;
    var W = 560, H = 400, ml = 58, mr = 18, mt = 18, mb = 56;
    var ax = niceAxis(Math.max.apply(null, conds.map(function (c) { return c.count_pct_dmso; }).concat([100])));
    var ay = niceAxis(Math.max.apply(null, conds.map(function (c) { return c.rms; })));
    function px(v) { return ml + v / ax.top * (W - ml - mr); }
    function py(v) { return H - mb - v / ay.top * (H - mt - mb); }
    var svg = s("svg", { class: "chart scatter", viewBox: "0 0 " + W + " " + H, role: "img",
      "aria-label": "Розсіювання: RMS профілю проти відсотка ядер від DMSO, " + conds.length + " умов. r Пірсона " + fmt(cr.pearson, 2) + ", Спірмена " + fmt(cr.spearman, 2) });
    ay.ticks.forEach(function (t) {
      svg.appendChild(s("line", { class: t === 0 ? "base" : "gl", x1: ml, x2: W - mr, y1: py(t), y2: py(t) }));
      svg.appendChild(s("text", { class: "tick", x: ml - 8, y: py(t) + 5, "text-anchor": "end" }, fmt(t, 0)));
    });
    ax.ticks.forEach(function (t) {
      svg.appendChild(s("text", { class: "tick", x: px(t), y: H - mb + 20, "text-anchor": "middle" }, fmt(t, 0)));
    });
    svg.appendChild(s("line", { class: "refl", x1: px(100), x2: px(100), y1: mt, y2: H - mb }));
    svg.appendChild(s("text", { class: "tick", x: px(100) - 6, y: mt + 12, "text-anchor": "end" }, "рівень DMSO"));
    svg.appendChild(s("text", { class: "axt", x: (ml + W - mr) / 2, y: H - 10, "text-anchor": "middle" }, "Ядер, % від DMSO"));
    svg.appendChild(s("text", { class: "axt", x: 16, y: (mt + H - mb) / 2, "text-anchor": "middle", transform: "rotate(-90 16 " + (mt + H - mb) / 2 + ")" }, "RMS профілю, SD контролю"));
    var pts = conds.map(function (c) { return { c: c, x: px(c.count_pct_dmso), y: py(c.rms), text: compLabel[c.compound_id] + " " + c.ec.slice(2) }; });
    placeLabels(pts.slice().sort(function (a, b) { return a.y - b.y; }), { x0: ml, x1: W - 2, y0: 2, y1: H - mb + 2 });
    pts.forEach(function (p) {
      svg.appendChild(s("circle", { class: "pt " + EC_STEP[p.c.ec], cx: p.x, cy: p.y, r: 6.5 },
        s("title", null, condLabel(p.c.condition_id) + ": ядер " + fmt(p.c.count_pct_dmso, 1) + " % від DMSO, RMS " + fmt(p.c.rms, 2))));
      // a label pushed away from its point gets a thin leader
      var lx = p.lab.anchor === "middle" ? p.lab.x : p.lab.x + (p.lab.anchor === "start" ? -3 : 3), ly = p.lab.y - (p.lab.y < p.y ? -3 : 13);
      if (Math.abs(p.lab.y - 5 - p.y) > 18 || Math.abs(p.lab.x - p.x) > 20) svg.appendChild(s("line", { class: "lead", x1: p.x, y1: p.y, x2: lx, y2: ly }));
      svg.appendChild(s("text", { class: "pl", x: p.lab.x, y: p.lab.y, "text-anchor": p.lab.anchor }, p.text));
    });
    var c = card("RMS профілю проти числа ядер", h("div", { class: "row" }, ecLegend(), svgExportBtn("rms_vs_nuclei", function () { return document.querySelector(".scatter"); })),
      h("p", { class: "stat" }, "r Пірсона ", h("b", { text: fmt(cr.pearson, 2) }), " · r Спірмена ", h("b", { text: fmt(cr.spearman, 2) }), " · n = " + cr.n + " умов"),
      svg,
      how("Кожна точка — одна умова; число біля назви — рівень EC. Що менше лишається ядер, то більший RMS профілю. 12 умов — це чотири сполуки на трьох EC одного планшета, вони не незалежні: r описує зв'язок, а не доводить, що профіль є наслідком загибелі клітин."),
      srcLine(cr.source, "r пораховано під час збирання сторінки"));
    c.id = "scatter-card";
    c.tabIndex = -1;
    return c;
  }
  // one sequential scale, light to ink: the darker the cell, the higher r
  function seqColor(t) {
    t = Math.max(0, Math.min(1, t));
    var c = [255, 255, 255].map(function (w, i) { return Math.round(w + (INK_RGB[i] - w) * t); });
    return "rgb(" + c.join(",") + ")";
  }
  function corrCard() {
    var pc = (D.derived || {}).profile_corr;
    if (!pc || pc.order.length < 2) return null;
    var n = pc.order.length, cs = 44, ml = 132, mt = 52;
    var W = ml + n * cs + 6, H = mt + n * cs + 6;
    var lo = Math.min(0, pc.min === null || pc.min === undefined ? 0 : pc.min);
    var tOf = function (v) { return (v - lo) / (1 - lo); };
    var svg = s("svg", { class: "chart corr", viewBox: "0 0 " + W + " " + H, role: "img",
      "aria-label": "Матриця кореляцій Пірсона між медіанними профілями " + n + " умов, впорядкована за сполукою і EC. Таблицю значень зберігає кнопка «Таблиця»." });
    svg.appendChild(hatchDefs());
    var conds = pc.order.map(function (id) { return condById[id]; });
    conds.forEach(function (c, i) {
      var first = i === 0 || conds[i - 1].compound_id !== c.compound_id;
      var span = conds.filter(function (x) { return x.compound_id === c.compound_id; }).length;
      if (first) {
        svg.appendChild(s("text", { class: "grp", x: ml + (i + span / 2) * cs, y: 16, "text-anchor": "middle" }, compLabel[c.compound_id]));
        svg.appendChild(s("text", { class: "grp", x: 4, y: mt + (i + span / 2) * cs + 5 }, compLabel[c.compound_id]));
        if (i) {
          svg.appendChild(s("line", { class: "sep", x1: ml + i * cs, x2: ml + i * cs, y1: mt - 20, y2: H - 6 }));
          svg.appendChild(s("line", { class: "sep", x1: ml - 44, x2: W - 6, y1: mt + i * cs, y2: mt + i * cs }));
        }
      }
      svg.appendChild(s("text", { class: "tick", x: ml + (i + 0.5) * cs, y: mt - 8, "text-anchor": "middle" }, c.ec.slice(2)));
      svg.appendChild(s("text", { class: "tick", x: ml - 10, y: mt + (i + 0.5) * cs + 5, "text-anchor": "end" }, c.ec.slice(2)));
    });
    pc.r.forEach(function (line, i) {
      line.forEach(function (v, j) {
        var x = ml + j * cs, y = mt + i * cs;
        if (i === j) { svg.appendChild(s("rect", { class: "diag", x: x + 1.5, y: y + 1.5, width: cs - 3, height: cs - 3, rx: 5 })); return; }
        svg.appendChild(s("rect", { class: "hcell", x: x + 1.5, y: y + 1.5, width: cs - 3, height: cs - 3, rx: 5, fill: v === null ? "url(#na-hatch)" : seqColor(tOf(v)) },
          s("title", null, condLabel(pc.order[i]) + " × " + condLabel(pc.order[j]) + ": r = " + (fmt(v, 2) || "немає"))));
        svg.appendChild(s("text", { class: "cv" + (v !== null && tOf(v) > 0.5 ? " on" : ""), x: x + cs / 2, y: y + cs / 2 + 5, "text-anchor": "middle" }, v === null ? "—" : fmt(v, 2)));
      });
    });
    var steps = [0, 0.25, 0.5, 0.75, 1];
    var scale = h("div", { class: "scale" }, h("span", null, "r = " + fmt(lo, 1)), h("span", { class: "ramp div", "aria-hidden": "true" }, steps.map(function (t) { return h("i", { style: { background: seqColor(t) } }); })), h("span", null, "1,0"),
      h("span", { class: "muted", text: "що темніша клітинка, то більш схожі профілі двох умов" }));
    var notes = [];
    if (pc.top && pc.low) {
      notes.push(h("p", { class: "stat" }, h("b", { text: "Що видно найбільше. " }), "Найсхожіші профілі — " + condLabel(pc.top.a) + " і " + condLabel(pc.top.b) + ", r = " + fmt(pc.top.r, 2) + "; найменш схожі — " + condLabel(pc.low.a) + " і " + condLabel(pc.low.b) + ", r = " + fmt(pc.low.r, 2) +
        ". У " + pc.n_high + " з " + pc.n_pairs + " пар умов r не менший за 0,8, серед них " + pc.n_high_cross + " пар різних сполук."));
      notes.push(h("p", { class: "stat" }, h("b", { text: "Чого матриця не передає. " }), "Сили ефекту (RMS) і того, чи можна назвати сполуку на новому рівні EC: це показують картки й таблиця вище. Усі профілі відраховано від тих самих чотирьох лунок DMSO, тому спільний зсув підвищує r між будь-якими умовами."));
    }
    return card("Кореляція профілів між 12 умовами", h("div", { class: "row" }, exportBtn("koreliatsiia_profiliv", function () {
      var out = [["умова"].concat(pc.order.map(condLabel))];
      pc.r.forEach(function (line, i) { out.push([condLabel(pc.order[i])].concat(line)); });
      return out;
    }), svgExportBtn("koreliatsiia_profiliv", function () { return document.querySelector(".corr"); })),
      h("div", { class: "grid corr-grid" }, h("div", null, svg, scale), h("div", { class: "stack" }, notes)),
      how("r Пірсона між медіанними профілями двох умов за всіма " + D.F.length + " ознаками. Порядок: сполука, далі EC20, EC50, EC90."),
      srcLine(pc.source, "r пораховано під час збирання сторінки"));
  }
  function plateSvg() {
    var cs = 26, ml = 204, mt = 28;
    var W = ml + 24 * cs + 6, H = mt + 16 * cs + 6;
    var svg = s("svg", { class: "plate", viewBox: "0 0 " + W + " " + H, role: "group", "aria-label": "Планшет 16 рядів на 24 колонки, 52 активні лунки" });
    for (var c = 1; c <= 24; c++) svg.appendChild(s("text", { x: ml + (c - 0.5) * cs, y: 16, "text-anchor": "middle" }, String(c)));
    var active = {}, rowCond = {};
    D.plate.wells.forEach(function (w) { active[w.row + w.col] = w; rowCond[w.row] = w.condition_id; });
    var cur = selectedWell().condition_id;
    D.plate.rows.forEach(function (r, i) {
      var y = mt + (i + 0.5) * cs + 4;
      svg.appendChild(s("text", { x: ml - 14, y: y, "text-anchor": "middle", class: "rowl" + (rowCond[r] ? " act" : "") }, r));
      if (rowCond[r]) svg.appendChild(s("text", { x: ml - 30, y: y, "text-anchor": "end", class: "cond" + (rowCond[r] === cur ? " sel" : "") }, condLabel(rowCond[r])));
    });
    D.plate.rows.forEach(function (r, i) {
      for (var c = 1; c <= 24; c++) {
        if (active[r + c]) continue;
        svg.appendChild(s("circle", { class: "well-empty", cx: ml + (c - 0.5) * cs, cy: mt + (i + 0.5) * cs, r: 3 }));
      }
    });
    var kIdx = D.plate.rows.indexOf("K");
    svg.appendChild(s("text", { x: ml - 30, y: mt + (kIdx + 0.5) * cs + 4, "text-anchor": "end", class: "row-k" }, "ряд K без лунок"));
    D.plate.wells.forEach(function (w) {
      var i = D.plate.rows.indexOf(w.row);
      var cx = ml + (w.col - 0.5) * cs, cy = mt + (i + 0.5) * cs;
      var cond = condById[w.condition_id];
      var step = cond.compound_id === "dmso" ? "w-dmso" : "w-" + EC_STEP[w.ec];
      var selected = state.ov.well === w.well;
      var g = s("g", {
        class: "well-g" + (selected ? " selected" : ""), role: "button", tabindex: selected ? "0" : "-1",
        "aria-pressed": selected ? "true" : "false",
        "aria-label": w.well + ", " + condLabel(w.condition_id) + ", повтор " + w.replicate,
        onclick: function () { selectWell(w.well); },
        onkeydown: function (e) { wellKey(e, w); }
      },
        s("circle", { class: "well " + step, cx: cx, cy: cy, r: 9.5 }),
        s("circle", { class: "well-ring", cx: cx, cy: cy, r: 12 }),
        s("title", null, w.well + " · " + condLabel(w.condition_id) + " · ядер: " + (fmt(w.count, 0) || "немає")));
      g.dataset.well = w.well;
      svg.appendChild(g);
    });
    return svg;
  }
  function selectWell(well, focus) {
    state.ov.well = well;
    render();
    if (focus !== false) {
      var el = document.querySelector('.well-g[data-well="' + well + '"]');
      if (el) el.focus();
    }
  }
  function wellKey(e, w) {
    var dirs = { ArrowRight: [0, 1], ArrowLeft: [0, -1], ArrowDown: [1, 0], ArrowUp: [-1, 0] };
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectWell(w.well); return; }
    var d = dirs[e.key];
    if (!d) return;
    e.preventDefault();
    var ri = D.plate.rows.indexOf(w.row);
    var best = null, bestScore = Infinity;
    D.plate.wells.forEach(function (o) {
      if (o.well === w.well) return;
      var dr = D.plate.rows.indexOf(o.row) - ri, dc = o.col - w.col;
      var along = d[0] ? dr * d[0] : dc * d[1];
      var across = d[0] ? Math.abs(dc) : Math.abs(dr);
      if (along <= 0) return;
      var score = along * 10 + across * 25;
      if (score < bestScore) { bestScore = score; best = o; }
    });
    if (best) selectWell(best.well);
  }
  function legend() {
    function item(cls, text) { return h("span", null, h("span", { class: "swatch " + cls }), text); }
    return h("div", { class: "legend" }, item("ring", "DMSO"), item("e20", "EC20"), item("e50", "EC50"), item("e90", "EC90"),
      item("sel", "обрана лунка (рамка)"), item("dot", "порожня позиція"));
  }
  function wellDetail() {
    var w = selectedWell();
    var c = condById[w.condition_id];
    var c1 = card("Лунка " + w.well, signalBadge(c.signal, c.condition_id));
    var kp = h("div", { class: "kpis" },
      kpi("Сполука", c.compound_id === "dmso" ? "DMSO" : compLabel[c.compound_id], c.ec ? c.ec : "контроль"),
      kpi("Ядер у лунці", val(w.count, 0), labelUk(D.plate.count_label)),
      kpi("RMS умови", val(c.rms, 2), c.n_features + " ознак"),
      kpi("медіанний r", val(c.median_r, 2), c.valid_pairs + " з 6 пар"));
    c1.appendChild(kp);
    c1.appendChild(h("dl", { class: "dl", style: { "margin-top": ".9rem" } },
      h("dt", { text: "Умова" }), h("dd", { text: condLabel(c.condition_id) }),
      h("dt", { text: "Повтор" }), h("dd", { text: String(w.replicate) + " з " + c.n_wells }),
      h("dt", { text: "Лунки умови" }), h("dd", { class: "wid", text: c.wells.join(" · ") }),
      h("dt", { text: "Ядер, середнє умови" }), h("dd", null, val(c.count_mean, 0)),
      h("dt", { text: "% від DMSO" }), h("dd", null, pct(c.count_pct_dmso)),
      h("dt", { text: "CV числа ядер" }), h("dd", null, c.count_cv === null ? val(null) : val(c.count_cv * 100, 1, " %")),
      h("dt", { text: "Статус" }), h("dd", null, signalBadge(c.signal, c.condition_id), c.reason ? h("span", { class: "muted small", text: "  " + roundNote(c.reason) }) : null)));
    if (w.row === "O") c1.appendChild(h("p", { class: "callout warn", style: { "margin-top": ".7rem" }, text: "Ряд O замість K: Cmpd 2 EC20 стоїть тут за картою планшета організаторів." }));
    c1.appendChild(how("Число ядер — для цієї однієї лунки. Відтворюваність і RMS — для всієї умови з " + c.n_wells + " лунок."));
    var pairs = h("table", null, h("thead", null, h("tr", null, h("th", { text: "Пара лунок" }), h("th", { class: "num", text: "r Пірсона" }), h("th", { text: "Чому немає значення" }))),
      h("tbody", null, c.pairs.map(function (p) {
        return h("tr", null, h("td", { class: "wid", text: p.well_a + " – " + p.well_b }), h("td", { class: "num" }, val(p.r, 2)), h("td", { class: "muted small", text: p.reason || "" }));
      })));
    var c2 = card("Шість пар повторів", h("span", { class: "muted small", text: "поріг відтворюваності: медіанний r ≥ 0,8" }), h("div", { class: "table-wrap" }, pairs));
    return [c1, c2];
  }
  function kpi(label, value, sub) {
    var txt = typeof value === "string" && !/^[−\d]/.test(value);
    return h("div", { class: "kpi" }, h("div", { class: txt ? "v txt" : "v" }, value), h("div", { class: "l", text: label }), sub ? h("div", { class: "s", text: sub }) : null);
  }
  // number with a bar behind it; the bar only scales the value shown next to it
  function barCell(v, max, digits, suffix, accent) {
    return h("td", { class: "num barcell" }, h("span", { class: "tbar" + (accent ? " acc" : "") },
      v === null || v === undefined ? null : h("i", { style: { width: "calc((100% - 4em) * " + Math.max(0, Math.min(1, v / max)) + ")" } }),
      h("span", { class: "tv" }, val(v, digits, suffix))));
  }
  function conditionsTable() {
    var cur = selectedWell().condition_id;
    var maxR = Math.max.apply(null, D.conditions.map(function (c) { return c.rms || 0; }).concat([1e-9]));
    var maxC = Math.max.apply(null, D.conditions.map(function (c) { return c.count_pct_dmso || 0; }).concat([1e-9]));
    // DMSO first, then compound by compound from EC20 to EC90
    var rank = function (c) { return c.compound_id === "dmso" ? -1 : compounds.findIndex(function (x) { return x.id === c.compound_id; }) * 10 + ECS.indexOf(c.ec); };
    var list = D.conditions.slice().sort(function (a, b) { return rank(a) - rank(b); });
    var rows = list.map(function (c) {
      return h("tr", {
        class: "clickable", "aria-selected": c.condition_id === cur ? "true" : "false", tabindex: "0",
        onclick: function () { selectWell(c.wells[0]); },
        onkeydown: function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectWell(c.wells[0]); } }
      },
        h("td", null, h("b", { text: condLabel(c.condition_id) })),
        h("td", { class: "wid small muted", text: c.wells.join(" ") }),
        h("td", { class: "num" }, val(c.count_mean, 0)), barCell(c.count_pct_dmso, maxC, 1, " %", false),
        barCell(c.rms, maxR, 2, "", true), h("td", { class: "num" }, val(c.median_r, 2)),
        h("td", { class: "num", text: c.valid_pairs + "/6" }), h("td", null, signalBadge(c.signal, c.condition_id)));
    });
    var heads = [["Умова"], ["Лунки"], ["Ядер, середнє", "num"], ["Ядер, % від DMSO", "bar"], ["RMS, SD контролю", "bar"], ["Медіанний r", "num"], ["Пари", "num"], ["Статус"]];
    var t = h("table", null, h("thead", null, h("tr", null, heads.map(function (x) { return h("th", { class: x[1] || null, text: x[0] }); }))), h("tbody", null, rows));
    return card("13 умов планшета", exportBtn("warmup_view", function () {
      var out = [["condition_id", "compound", "ec", "count_mean", "count_pct_dmso", "rms", "median_r", "valid_pairs", "signal"]];
      list.forEach(function (c) { out.push([c.condition_id, c.compound, c.ec, c.count_mean, c.count_pct_dmso, c.rms, c.median_r, c.valid_pairs, c.signal]); });
      return out;
    }), h("div", { class: "table-wrap" }, t),
      how("Слабкі умови не видалено. Смужки біля чисел лише масштабують показане значення. Медіанний r для DMSO не є оцінкою відтворюваності: це контроль."),
      srcLine("main/warmup.csv", "main/pairs.csv"));
  }

  // --------------------------------------------------------------- explorer
  function compOptions(disabledId) {
    return compounds.map(function (c) { return { value: c.id, label: c.label, disabled: c.id === disabledId }; });
  }
  function findingFor(comp) {
    return (D.findings || []).filter(function (x) { return x.compound.toLowerCase().replace(" ", "") === comp; });
  }
  function renderExplorer(root) {
    var ex = state.ex;
    var cid = ex.compound + "_" + ex.ec.toLowerCase();
    var cond = condById[cid];
    root.appendChild(viewHead("explorer", "Профіль сполуки"));
    var chOpts = [{ value: "all", label: "Усі канали" }].concat(CHANNELS.map(function (c) { return { value: c.id, label: c.name }; }));
    root.appendChild(h("div", { class: "toolbar" },
      seg("Сполука", compOptions(), ex.compound, function (v) { ex.compound = v; render(); }),
      seg("EC", ECS.map(function (e) { return { value: e, label: e }; }), ex.ec, function (v) { ex.ec = v; render(); }),
      seg("Канал", chOpts, ex.channel, function (v) { ex.channel = v; render(); })));
    root.appendChild(h("div", { class: "card-head hero-head" }, h("h2", { text: condLabel(cid) }), signalBadge(cond.signal, cid)));
    root.appendChild(hero([
      kpi("RMS профілю, SD контролю", val(cond.rms, 2), cond.n_features + " ознак"),
      kpi("медіанний r повторів", val(cond.median_r, 2), cond.valid_pairs + " з 6 пар"),
      kpi("ядер, % від DMSO", pct(cond.count_pct_dmso), "середнє 4 лунок"),
      kpi("CV числа ядер", cond.count_cv === null ? val(null) : val(cond.count_cv * 100, 1, " %"), "між 4 лунками умови")], null, 0));

    var grid = h("div", { class: "grid cols-ex" });
    grid.appendChild(h("div", { class: "stack" }, cellCard(cid), channelTable(cid)));
    grid.appendChild(doseCard(ex.compound, cid));
    root.appendChild(grid);
    root.appendChild(gap());
    root.appendChild(driversCard(cid));
    root.appendChild(gap());
    root.appendChild(findingsCard(ex.compound));
    root.appendChild(gap());
    root.appendChild(interpretationCard(ex.compound));
    var f = findingFor(ex.compound)[0];
    root.appendChild(limit(f && f.limitation ? humanize(f.limitation) + " " : "", "Три рівні EC з окремого тесту життєздатності не відновлюють неперервну криву. Частка Σp² описує розмір ефекту, а не причинність і не внесок у класифікацію."));
  }
  function channelRows(cid) {
    return (D.channels || []).filter(function (r) { return r.condition_id === cid; });
  }
  function cellCard(cid) {
    var rows = channelRows(cid);
    var byCh = {};
    rows.forEach(function (r) { byCh[r.channel] = r; });
    var maxShare = Math.max.apply(null, rows.map(function (r) { return r.share || 0; }).concat([1e-9]));
    // tint of one accent: 0 when the channel has no data, up to full for the largest share
    function tint(ch) {
      var r = byCh[ch.id];
      if (!r || r.share === null) return null;
      return 0.06 + 0.49 * (r.share / maxShare); // capped: ink text keeps >= 5.9:1 on every chip
    }
    function fillAttrs(ch, k) {
      var t = tint(ch);
      return t === null ? { fill: "url(#na-hatch)" } : { "fill-opacity": t * (k || 1) };
    }
    var LABELS = { wv4: [398, 128, 50], wv2: [306, 124, 104], wv1: [272, 170, 158], wv3: [235, 187, 212], wv5: [366, 212, 266] };
    function region(ch, shapes) {
      var active = state.ex.channel === ch.id;
      var r = byCh[ch.id];
      var shareTxt = !r ? "немає даних" : r.share === null ? "немає значення: у наборі відібраних ознак цього каналу немає" : "частка " + fmt(r.share * 100, 1) + " %";
      var L = LABELS[ch.id];
      var g = s("g", {
        class: "cell-region" + (active ? " active" : ""), role: "button", tabindex: "0", "aria-pressed": active ? "true" : "false",
        "aria-label": ch.id + " " + ch.name + ", " + ch.what + ", " + shareTxt,
        onclick: function () { state.ex.channel = active ? "all" : ch.id; render(); focusSel('.cell-region[data-ch="' + ch.id + '"]'); },
        onkeydown: function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); this.dispatchEvent(new Event("click")); } }
      }, shapes,
        s("path", { class: "leader", d: "M" + L[0] + "," + L[1] + " L452," + (L[2] - 4) + " H464" }),
        s("text", { class: "nm", x: 470, y: L[2] }, ch.name),
        s("text", { class: "what", x: 470, y: L[2] + 19 }, ch.what),
        s("title", null, ch.id + " · " + ch.name + " (" + ch.what + "): " + shareTxt));
      g.dataset.ch = ch.id;
      return g;
    }
    function sh(tag, ch, attrs, k, hit) {
      var a = fillAttrs(ch, k);
      Object.keys(attrs).forEach(function (key) { a[key] = attrs[key]; });
      a.class = "shape" + (hit ? " hit" : "");
      return s(tag, a);
    }
    var C = {};
    CHANNELS.forEach(function (ch) { C[ch.id] = ch; });
    var svg = s("svg", { class: "cell-svg", viewBox: "50 22 664 284", role: "group", "aria-label": "Схема клітини з п'ятьма каналами. Не мікрофотографія." },
      hatchDefs(),
      region(C.wv4, [
        sh("path", C.wv4, { d: "M70,170 C60,95 140,40 235,42 C330,44 410,90 405,165 C400,245 330,290 230,288 C130,286 80,245 70,170 Z" }, 0.5, true),
        s("path", { class: "shape nofill", d: "M300,120 q22,-8 40,6 M296,132 q26,-8 46,8 M294,145 q26,-6 44,10", "stroke-linecap": "round" })
      ]),
      region(C.wv2, [
        sh("ellipse", C.wv2, { cx: 210, cy: 168, rx: 112, ry: 82, "stroke-dasharray": "5 4" }, 1, true)
      ]),
      region(C.wv5, [
        sh("ellipse", C.wv5, { cx: 345, cy: 210, rx: 22, ry: 9, transform: "rotate(20 345 210)" }, 1, true),
        sh("ellipse", C.wv5, { cx: 120, cy: 105, rx: 20, ry: 9, transform: "rotate(-25 120 105)" }),
        sh("ellipse", C.wv5, { cx: 150, cy: 255, rx: 19, ry: 8, transform: "rotate(10 150 255)" }),
        sh("ellipse", C.wv5, { cx: 360, cy: 95, rx: 16, ry: 7, transform: "rotate(30 360 95)" })
      ]),
      region(C.wv1, [
        sh("ellipse", C.wv1, { cx: 205, cy: 170, rx: 70, ry: 52 }, 1, true)
      ]),
      region(C.wv3, [
        sh("circle", C.wv3, { cx: 226, cy: 184, r: 10 }, 1, true),
        sh("circle", C.wv3, { cx: 188, cy: 160, r: 12 }),
        sh("circle", C.wv3, { cx: 300, cy: 240, r: 4 }), sh("circle", C.wv3, { cx: 112, cy: 200, r: 4 }), sh("circle", C.wv3, { cx: 268, cy: 82, r: 4 })
      ]));
    var buttons = h("div", { class: "chan-list" }, CHANNELS.map(function (ch) {
      var r = byCh[ch.id];
      var active = state.ex.channel === ch.id;
      var t = tint(ch);
      return h("button", {
        type: "button", class: "chan-btn", "aria-pressed": active ? "true" : "false",
        title: ch.id + " · " + ch.what,
        onclick: function () { state.ex.channel = active ? "all" : ch.id; render(); }
      }, t === null ? null : h("span", { class: "tint", "aria-hidden": "true", style: { opacity: String(t) } }),
        h("b", null, ch.name),
        h("span", { class: "cv" }, r ? (r.share === null ? val(null) : pct(r.share * 100, 0)) : h("span", { class: "muted", text: "—" })));
    }));
    var model = cell3d(byCh, maxShare, svg);
    return card("Частка каналу в Σp²", h("span", { class: "schematic-tag", text: "Схема · не мікрофотографія" }), model || svg,
      how(hasAnalysis
        ? (model ? "Тривимірна схема клітини. Що більша частка Σp² каналу в загальній сумі, то щільніша й темніша його структура; ближчі точки більші, дальні — дрібні й бліді. Бліді кільця: значення немає, бо ознак каналу серед відібраних не лишилось. Мембрана й апарат Гольджі — один канал AGP. Клік по структурі або кнопці каналу фільтрує таблицю ознак." : "Насиченість заливки = частка Σp² каналу в загальній сумі. Штрихування = NA: ознак каналу немає у F. Клік обирає канал для таблиці ознак.")
        : "Частки каналів ще не отримано: заливки нейтральні."),
      srcLine("analysis/channels.csv"));
  }
  // ---- 3D cell: own perspective projection on canvas, no libraries (CSP forbids them).
  // Schematic, not a micrograph: geometry is fixed and only the ink density of each
  // structure comes from the data (the channel's share of Σp² for the chosen condition).
  var CELL_STRUCTS = [
    { ch: "wv4", name: "Плазматична мембрана", short: "Мембрана", what: "плазматична мембрана, актин" },
    { ch: "wv4", name: "Апарат Гольджі", short: "Гольджі", what: "Гольджі" },
    { ch: "wv2", name: "Ендоплазматичний ретикулум", short: "ЕР", what: "ЕР" },
    { ch: "wv1", name: "Ядро", short: "Ядро", what: "ДНК" },
    { ch: "wv3", name: "Ядерця і РНК цитоплазми", short: "Ядерця, РНК", what: "ядерця, РНК цитоплазми" },
    { ch: "wv5", name: "Мітохондрії", short: "Мітохондрії", what: "мітохондрії" }
  ];
  // hover picks the smaller structure first: inner bodies sit under the membrane and ER
  var CELL_PICK_ORDER = [4, 5, 1, 3, 2, 0];
  var CELL_ANCHORS = [[0.98, -0.42, 0], [0.5, 0.36, 0], [-0.62, -0.52, 0], [-0.18, -0.36, 0.1], [0.0, 0.15, 0.2], [0.55, -0.32, 0.1]];
  // contrast of the 3D cell: the chosen channel in the accent, the others step back but stay readable
  var CELL_ON = "#00857C", CELL_OFF = "#9FACB7", CELL_INK = "#0B2233", CELL_OUTLINE = "#DDE3E8";
  var CELL_ON_ALPHA = 0.9, CELL_OFF_ALPHA = 0.4, CELL_ALL_FLOOR = 0.35, CELL_MIN_R = 1.5;
  // convex hull of projected points (monotone chain): the silhouette of a structure on the screen
  function hull(points) {
    var p = points.slice().sort(function (a, b) { return a.sx - b.sx || a.sy - b.sy; });
    if (p.length < 3) return p;
    function cross(o, a, b) { return (a.sx - o.sx) * (b.sy - o.sy) - (a.sy - o.sy) * (b.sx - o.sx); }
    function half(list) {
      return list.reduce(function (acc, q) {
        var out = acc.slice();
        while (out.length >= 2 && cross(out[out.length - 2], out[out.length - 1], q) <= 0) out.pop();
        return out.concat([q]);
      }, []);
    }
    var lower = half(p), upper = half(p.slice().reverse());
    return lower.slice(0, -1).concat(upper.slice(0, -1));
  }
  var _cellPts = null;
  function cellPoints() {
    if (_cellPts) return _cellPts;
    var seed = 20261220;
    function rnd() { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; }
    function sph() { var u = rnd() * 2 - 1, a = rnd() * Math.PI * 2, q = Math.sqrt(1 - u * u); return [q * Math.cos(a), q * Math.sin(a), u]; }
    var pts = [];
    function add(st, x, y, z, r) { pts.push({ s: st, x: x, y: y, z: z, r: r, u: (pts.length * 0.61803398875) % 1 }); } // u: fixed rank used to thin a structure by its share
    var N = [-0.14, 0.02, 0], NR = [0.42, 0.33, 0.26];
    function inCell(x, y, z, k) { return (x * x) / (1.0 * k) + (y * y) / (0.58 * k) + (z * z) / (0.16 * k) < 1; }
    function inNucleus(x, y, z, k) { var a = (x - N[0]) / NR[0], b = (y - N[1]) / NR[1], c = (z - N[2]) / NR[2]; return a * a + b * b + c * c < k; }
    var i, d, k;
    for (i = 0; i < 950; i++) { d = sph(); k = 1 + 0.07 * Math.sin(3 * Math.atan2(d[1], d[0])) * (1 - d[2] * d[2]); add(0, d[0] * 1.02 * k, d[1] * 0.78 * k, d[2] * 0.42, 1.1); }
    for (var g = 0; g < 5; g++) {
      var R = 0.2 + 0.045 * g;
      for (var j = 0; j < 30; j++) { var t = (j / 29 - 0.5) * 1.5; for (var zz = -1; zz <= 1; zz++) add(1, 0.2 + R * Math.cos(t), 0.12 + R * Math.sin(t), zz * 0.05 + (rnd() - 0.5) * 0.02, 1.6); }
    }
    var n = 0;
    while (n < 700) {
      d = sph(); var L = Math.floor(rnd() * 3);
      var sc = 1.35 + 0.32 * L + 0.07 * Math.sin(5 * Math.atan2(d[1], d[0]) + L * 1.7);
      var x = N[0] + d[0] * NR[0] * sc, y = N[1] + d[1] * NR[1] * sc, z = N[2] + d[2] * NR[2] * sc * 0.9;
      if (!inCell(x, y, z, 0.86)) continue;
      add(2, x, y, z, 1.25); n++;
    }
    for (i = 0; i < 700; i++) { d = sph(); add(3, N[0] + d[0] * NR[0], N[1] + d[1] * NR[1], N[2] + d[2] * NR[2], 1.5); }
    [[-0.1, 0.06, 0.03, 0.075], [0.09, -0.06, 0.0, 0.06], [0.0, 0.12, -0.05, 0.05]].forEach(function (c) {
      for (var m = 0; m < 80; m++) { var q = sph(), rr = c[3] * Math.cbrt(rnd()); add(4, N[0] + c[0] + q[0] * rr, N[1] + c[1] + q[1] * rr, N[2] + c[2] + q[2] * rr, 2.0); }
    });
    n = 0;
    while (n < 130) {
      var p = [(rnd() * 2 - 1) * 0.95, (rnd() * 2 - 1) * 0.72, (rnd() * 2 - 1) * 0.36];
      if (!inCell(p[0], p[1], p[2], 0.8) || inNucleus(p[0], p[1], p[2], 1.4)) continue;
      add(4, p[0], p[1], p[2], 1.0); n++;
    }
    n = 0;
    while (n < 18) {
      var c0 = [(rnd() * 2 - 1) * 0.9, (rnd() * 2 - 1) * 0.66, (rnd() * 2 - 1) * 0.28];
      if (!inCell(c0[0], c0[1], c0[2], 0.78) || inNucleus(c0[0], c0[1], c0[2], 1.6)) continue;
      var dir = sph(), len = 0.09 + 0.09 * rnd();
      for (var m2 = 0; m2 < 26; m2++) {
        var f = m2 / 25 - 0.5, jit = sph();
        add(5, c0[0] + dir[0] * len * f + jit[0] * 0.018, c0[1] + dir[1] * len * f + jit[1] * 0.018, c0[2] + dir[2] * len * f * 0.5 + jit[2] * 0.012, 1.7);
      }
      n++;
    }
    _cellPts = pts;
    return pts;
  }
  function cell3d(byCh, maxShare, fallback) {
    if (!window.CanvasRenderingContext2D) return null; // jsdom and very old browsers: flat schematic
    var cv = h("canvas", { tabindex: "0", role: "img" });
    var ctx = null;
    try { ctx = cv.getContext("2d"); } catch (err) { ctx = null; }
    if (!ctx) return null;
    var tip = h("div", { class: "tip", hidden: true });
    var wrap = h("div", { class: "cell3d" }, cv, tip,
      h("p", { class: "hint", text: "Перетягніть мишею або натисніть стрілки, щоб обертати. Наведіть на структуру — підпис; клік фільтрує таблицю ознак за її каналом." }));
    var pts = cellPoints();
    var still = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    var rot = state.ex.rot || (state.ex.rot = { yaw: -0.35, pitch: 0.45, auto: !still, phase: 0 });
    var hover = null, proj = [], W = 0, H = 460, failed = false;
    var spin = still ? null : h("button", { type: "button", class: "btn ghost spin", onclick: function () { setAuto(!rot.auto); } });
    function setAuto(on) {
      rot.auto = on;
      if (spin) { spin.textContent = on ? "Зупинити обертання" : "Обертати повільно"; spin.setAttribute("aria-pressed", on ? "true" : "false"); }
      if (on) loop();
    }
    if (spin) wrap.appendChild(spin);
    var font = getComputedStyle(document.body).fontFamily;
    function share(ch) { var r = byCh[ch]; return !r || r.share === null || r.share === undefined ? null : r.share; }
    function shareText(ch) { var r = byCh[ch]; return !r ? "немає даних" : r.share === null ? "немає значення: у наборі відібраних ознак цього каналу немає" : "частка Σp² " + fmt(r.share * 100, 1) + " %"; }
    function chName(ch) { var c = CHANNELS.find(function (x) { return x.id === ch; }); return c ? c.name + " (" + c.id + ")" : ch; }
    // second line of a label: channel and its share, "DNA 40 %"
    function chShort(ch) {
      var c = CHANNELS.find(function (x) { return x.id === ch; }), v = share(ch);
      return (c ? c.name : ch) + " " + (v === null ? "немає" : fmt(v * 100, 0) + " %");
    }
    cv.setAttribute("aria-label", "Тривимірна схема клітини, не мікрофотографія. " + CHANNELS.map(function (c) { return c.name + ": " + shareText(c.id); }).join("; ") + ". Канал можна обрати кнопками нижче.");
    function project(x, y, z, cyw, syw, cp, sp, sc) {
      var x1 = x * cyw + z * syw, z1 = -x * syw + z * cyw;
      var y1 = y * cp - z1 * sp, z2 = y * sp + z1 * cp;
      var f = 3.4 / (3.4 - z2);
      return { sx: W / 2 + x1 * sc * f, sy: H / 2 + y1 * sc * f, z: z2, f: f };
    }
    function draw() {
      if (failed) return;
      try {
        W = wrap.clientWidth || 560;
        H = cv.clientHeight || 460;
        var dpr = window.devicePixelRatio || 1;
        if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, W, H);
        var cyw = Math.cos(rot.yaw), syw = Math.sin(rot.yaw), cp = Math.cos(rot.pitch), sp = Math.sin(rot.pitch);
        var sc = Math.max(60, Math.min((W - 230) * 0.5, H * 0.6));
        proj = pts.map(function (p) { var q = project(p.x, p.y, p.z, cyw, syw, cp, sp, sc); q.p = p; return q; });
        proj.sort(function (a, b) { return a.z - b.z; });
        var sel = state.ex.channel;
        // thin silhouettes of the cell and the nucleus: the shape reads in every mode, whatever the shares are
        [0, 3].forEach(function (si) {
          var ring = hull(proj.filter(function (q) { return q.p.s === si; }));
          if (ring.length < 3) return;
          ctx.beginPath();
          ring.forEach(function (q, k) { if (k) ctx.lineTo(q.sx, q.sy); else ctx.moveTo(q.sx, q.sy); });
          ctx.closePath();
          ctx.globalAlpha = 1;
          ctx.strokeStyle = CELL_OUTLINE;
          ctx.lineWidth = 1.5;
          ctx.stroke();
        });
        proj.forEach(function (q) {
          var st = CELL_STRUCTS[q.p.s];
          var v = share(st.ch);
          var rel = v === null ? 0 : v / maxShare;
          // share of the channel thins the structure: the smallest one keeps almost half of its points
          if (q.p.u > (v === null ? 0.35 : 0.45 + 0.55 * rel)) return;
          var on = sel === st.ch, focusOut = sel !== "all" && !on, hot = hover === q.p.s;
          // depth is carried by the size of a point, never by its opacity
          var rad = Math.max(CELL_MIN_R, q.p.r * Math.pow(q.f, 3)) * (on ? 1.35 : 1);
          ctx.beginPath();
          ctx.arc(q.sx, q.sy, rad, 0, Math.PI * 2);
          if (v === null) {
            ctx.globalAlpha = focusOut ? CELL_OFF_ALPHA : 0.7;
            ctx.strokeStyle = hot ? CELL_INK : CELL_OFF;
            ctx.lineWidth = 1;
            ctx.stroke();
          } else if (on) {
            ctx.globalAlpha = hot ? 1 : CELL_ON_ALPHA;
            ctx.fillStyle = CELL_ON;
            ctx.fill();
          } else if (focusOut) {
            ctx.globalAlpha = hot ? 0.8 : CELL_OFF_ALPHA;
            ctx.fillStyle = hot ? CELL_INK : CELL_OFF;
            ctx.fill();
          } else {
            // all channels: opacity follows the share and never drops under the floor
            ctx.globalAlpha = hot ? 1 : CELL_ALL_FLOOR + (1 - CELL_ALL_FLOOR) * rel;
            ctx.fillStyle = CELL_INK;
            ctx.fill();
          }
        });
        ctx.globalAlpha = 1;
        // labels sit outside the cell in two columns: three structures left, three right, each column in the
        // vertical order of its anchors, so the thin leaders do not cross
        var labs = CELL_STRUCTS.map(function (st, i) {
          var a = CELL_ANCHORS[i];
          var q = project(a[0], a[1], a[2], cyw, syw, cp, sp, sc);
          return { i: i, ax: q.sx, ay: q.sy, name: st.short, sub: chShort(st.ch) };
        }).sort(function (a, b) { return a.ax - b.ax; });
        var half = Math.ceil(labs.length / 2);
        labs.forEach(function (l, k) { l.right = k >= half; });
        [false, true].forEach(function (side) {
          var col = labs.filter(function (l) { return l.right === side; }).sort(function (a, b) { return a.ay - b.ay; });
          var gapY = Math.min(96, (H - 60) / col.length), y0 = H / 2 - gapY * (col.length - 1) / 2;
          col.forEach(function (l, k) { l.y = y0 + k * gapY; });
        });
        labs.forEach(function (l) {
          var on = sel === CELL_STRUCTS[l.i].ch;
          var hot = hover === l.i;
          ctx.font = (on ? "800" : "700") + " 14px " + font;
          var w1 = ctx.measureText(l.name).width;
          ctx.font = "500 14px " + font;
          var w2 = ctx.measureText(l.sub).width, w = Math.max(w1, w2);
          var x = l.right ? W - 4 - w : 4;
          var lx = l.right ? x - 6 : x + w + 6;
          ctx.globalAlpha = 1;
          ctx.strokeStyle = on || hot ? CELL_INK : CELL_OFF;
          ctx.lineWidth = on ? 1.6 : 1;
          ctx.beginPath(); ctx.moveTo(lx, l.y + 4); ctx.lineTo(l.ax, l.ay); ctx.stroke();
          ctx.beginPath(); ctx.arc(l.ax, l.ay, 2.5, 0, Math.PI * 2); ctx.fillStyle = on ? CELL_ON : CELL_INK; ctx.fill();
          ctx.fillStyle = CELL_INK;
          ctx.font = (on ? "800" : "700") + " 14px " + font; ctx.fillText(l.name, x, l.y);
          ctx.font = "500 14px " + font; ctx.fillStyle = "#5A6B7A"; ctx.fillText(l.sub, x, l.y + 18);
          ctx.globalAlpha = 1;
        });
      } catch (err) {
        failed = true;
        if (fallback && wrap.parentNode) wrap.parentNode.replaceChild(fallback, wrap);
      }
    }
    function pick(mx, my) {
      var best = {};
      for (var i = proj.length - 1; i >= 0; i--) {
        var q = proj[i], dx = q.sx - mx, dy = q.sy - my, d2 = dx * dx + dy * dy;
        var lim = Math.max(7, q.p.r * q.f + 4);
        if (d2 < lim * lim && (best[q.p.s] === undefined || d2 < best[q.p.s])) best[q.p.s] = d2;
      }
      for (var k = 0; k < CELL_PICK_ORDER.length; k++) if (best[CELL_PICK_ORDER[k]] !== undefined) return CELL_PICK_ORDER[k];
      return null;
    }
    function showTip(i, mx, my) {
      if (i === null) { tip.hidden = true; return; }
      var st = CELL_STRUCTS[i];
      tip.textContent = st.name + " · " + chName(st.ch) + " · " + shareText(st.ch);
      tip.style.left = mx + "px"; tip.style.top = my + "px";
      tip.hidden = false;
    }
    var drag = null;
    cv.addEventListener("pointerdown", function (e) { setAuto(false); drag = { x: e.clientX, y: e.clientY, moved: 0 }; try { cv.setPointerCapture(e.pointerId); } catch (err) { /* old browsers */ } });
    cv.addEventListener("pointermove", function (e) {
      var b = cv.getBoundingClientRect(), mx = e.clientX - b.left, my = e.clientY - b.top;
      if (drag) {
        var dx = e.clientX - drag.x, dy = e.clientY - drag.y;
        drag.moved += Math.abs(dx) + Math.abs(dy);
        drag.x = e.clientX; drag.y = e.clientY;
        rot.yaw += dx * 0.01;
        rot.pitch = Math.max(-1.45, Math.min(1.45, rot.pitch + dy * 0.01));
        tip.hidden = true;
        draw();
        return;
      }
      var i = pick(mx, my);
      if (i !== hover) { hover = i; draw(); }
      showTip(i, mx, my);
      cv.style.cursor = i === null ? "grab" : "pointer";
    });
    cv.addEventListener("pointerup", function (e) {
      var wasClick = drag && drag.moved < 5;
      drag = null;
      if (!wasClick) return;
      var b = cv.getBoundingClientRect();
      var i = pick(e.clientX - b.left, e.clientY - b.top);
      if (i === null) return;
      var ch = CELL_STRUCTS[i].ch;
      state.ex.channel = state.ex.channel === ch ? "all" : ch;
      render();
      focusSel(".cell3d canvas");
    });
    cv.addEventListener("pointerleave", function () { if (!drag && hover !== null) { hover = null; draw(); } tip.hidden = true; });
    cv.addEventListener("keydown", function (e) {
      var step = 0.18;
      if (e.key === "ArrowLeft") rot.yaw -= step;
      else if (e.key === "ArrowRight") rot.yaw += step;
      else if (e.key === "ArrowUp") rot.pitch = Math.max(-1.45, rot.pitch - step);
      else if (e.key === "ArrowDown") rot.pitch = Math.min(1.45, rot.pitch + step);
      else if (e.key === "Home") { rot.yaw = -0.35; rot.pitch = 0.45; }
      else return;
      setAuto(false);
      e.preventDefault();
      e.stopPropagation();
      draw();
    });
    cell3d.redraw = draw;
    if (!cell3d.bound) {
      cell3d.bound = true;
      window.addEventListener("resize", function () { if (cell3d.redraw) cell3d.redraw(); });
    }
    // slow sway around the vertical axis; stops for good on the first interaction, never starts with reduced motion
    var last = 0;
    function loop() {
      if (cell3d.raf) cancelAnimationFrame(cell3d.raf);
      cell3d.raf = requestAnimationFrame(function tick(ts) {
        if (!rot.auto || failed || !cv.isConnected) { cell3d.raf = 0; return; }
        var dt = last ? Math.min(64, ts - last) : 16;
        last = ts;
        var before = Math.sin(rot.phase);
        rot.phase += dt * 0.00045;
        rot.yaw += 0.45 * (Math.sin(rot.phase) - before);
        draw();
        cell3d.raf = requestAnimationFrame(tick);
      });
    }
    setAuto(rot.auto && !still);
    requestAnimationFrame(draw);
    return wrap;
  }
  function focusSel(sel) { var el = document.querySelector(sel); if (el) el.focus(); }
  function channelTable(cid) {
    var rows = channelRows(cid);
    if (!rows.length) return card("Канали", null, empty("Немає analysis/channels.csv", "Таблиця з'явиться після передачі результатів аналізу."));
    var t = h("table", null, h("thead", null, h("tr", null, h("th", { text: "Канал" }), h("th", { class: "num", text: "Ознак" }), h("th", { class: "num", text: "Середнє z²" }), h("th", { class: "num", text: "Частка Σp²" }))),
      h("tbody", null, CHANNELS.map(function (ch) {
        var r = rows.find(function (x) { return x.channel === ch.id; }) || {};
        var pickCh = function () { state.ex.channel = state.ex.channel === ch.id ? "all" : ch.id; render(); focusSel(".chan-table tr[aria-selected='true']"); };
        return h("tr", { class: "clickable", tabindex: "0", "data-ch": ch.id, "aria-selected": state.ex.channel === ch.id ? "true" : "false", onclick: pickCh,
          onkeydown: function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pickCh(); } } },
          h("td", null, h("b", { text: ch.name }), h("span", { class: "muted", text: " · " + ch.what })),
          h("td", { class: "num", text: r.n_features === undefined ? "—" : String(r.n_features) }),
          h("td", { class: "num" }, val(r.mean_z2, 1)), h("td", { class: "num" }, r.share === null || r.share === undefined ? val(null) : pct(r.share * 100)));
      })));
    t.classList.add("chan-table");
    return card("Канали умови", h("span", { class: "muted small", text: "рядок вибирає канал для таблиці ознак" }), h("div", { class: "table-wrap" }, t),
      h("p", { class: "muted small chan-note", text: "Середнє z² враховує різну кількість ознак у каналі; частка показує внесок каналу в загальну суму. Порожнє значення не означає, що змін немає: у каналі просто не лишилось відібраних ознак." }));
  }
  // a visible, labelled hypothesis for a compound whose RMS does not grow up to EC90
  function doseHypothesis(comp, d) {
    var c50 = condOf(comp, "EC50"), c90 = condOf(comp, "EC90");
    if (!d || d.trend === "nondecreasing" || !c50 || !c90 || c90.rms === null || c50.rms === null || c90.rms >= c50.rms) return null;
    return h("p", { class: "callout warn", role: "note", style: { "margin-top": ".7rem" } }, h("b", { text: "Гіпотеза про спад на EC90. " }),
      "RMS у " + compLabel[comp] + " на EC90 менший, ніж на EC50 (" + fmt(c90.rms, 1) + " проти " + fmt(c50.rms, 1) + "), а ядер на EC90 лишається " + fmt(c90.count_pct_dmso, 0) + " %. Можливо, виміряно вже клітини, найменше зачеплені речовиною. Це припущення, а не встановлений факт: один планшет не дає його перевірити.");
  }
  function doseCard(comp, cid) {
    var d = (D.dose || []).find(function (x) { return x.compound === comp; });
    var info = d ? h("dl", { class: "dl" },
      h("dt", { text: "Тренд RMS" }), h("dd", { text: trendUk(d.trend) }),
      h("dt", { text: "Перший відтворюваний рівень" }), h("dd", { text: d.first_signal_ec }),
      h("dt", { text: "Приріст RMS між рівнями EC" }), h("dd", null, "EC20 → EC50: ", val(d.d20_50, 1, null), " · EC50 → EC90: ", val(d.d50_90, 1, null)))
      : h("p", { class: "callout gray", text: "analysis/dose.csv ще немає: показано RMS умов із main/warmup.csv без висновку про тренд." });
    return card("Доза: RMS і число ядер", h("div", { class: "row" }, h("span", { class: "muted small", text: "рамка: обрана умова" }), ecLegend()),
      h("div", { class: "grid dose2" },
        h("div", null, h("p", { class: "muted small", style: { "margin-bottom": ".4rem" }, text: "RMS профілю, SD контролю" }),
          ecBars({ label: "RMS за трьома рівнями EC для " + compLabel[comp], get: function (c) { return c.rms; }, digits: 1, hi: cid, focus: comp })),
        h("div", null, h("p", { class: "muted small", style: { "margin-bottom": ".4rem" }, text: "Ядер, % від DMSO" }),
          ecBars({ label: "Число ядер у відсотках від DMSO для " + compLabel[comp], get: function (c) { return c.count_pct_dmso; }, digits: 0, hi: cid, focus: comp, ref: 100, refLabel: "100 % = DMSO" }))),
      h("div", { style: { "margin-top": ".9rem" } }, info),
      doseHypothesis(comp, d),
      how("Три рівні EC з окремого тесту життєздатності не відновлюють неперервну криву. Шкала RMS спільна для всіх умов."),
      figure("dose", "Рисунок дозової залежності"), srcLine("main/warmup.csv", d ? "analysis/dose.csv" : null));
  }
  function driversCard(cid) {
    if (!hasAnalysis || !D.drivers || !D.drivers[cid]) return card("Провідні ознаки", null, empty("Немає analysis/drivers.csv", "Список з'явиться після передачі результатів аналізу."));
    var ch = state.ex.channel;
    var all = D.drivers[cid];
    var list = all.filter(function (d) { return ch === "all" || d.channel === ch; }).slice(0, 10);
    var cond = condById[cid];
    if (!list.length) {
      var chn = CHANNELS.find(function (c) { return c.id === ch; });
      return card("Провідні ознаки · " + (chn ? chn.name : ""), null,
        empty("У каналі немає відібраних ознак", "Для " + (chn ? chn.id : ch) + " у наборі F цього запуску немає жодної ознаки. Значення немає; це не означає, що змін немає."));
    }
    var m = Math.max.apply(null, list.map(function (d) { return Math.abs(d.median_z || 0); }).concat([1e-9]));
    var idx = {};
    D.F.forEach(function (f, i) { idx[f] = i; });
    var repMax = 1e-9;
    list.forEach(function (d) { cond.wells.forEach(function (w) { var v = D.z_wells[w][idx[d.feature_id]]; if (v !== null) repMax = Math.max(repMax, Math.abs(v)); }); });
    var rows = list.map(function (d) {
      var fm = feat(d.feature_id);
      var v = d.median_z;
      var wpct = v === null ? 0 : (Math.abs(v) / m) * 50;
      var bar = h("div", { class: "zbar", title: "медіанний z = " + (fmt(v) || "немає") },
        h("i", { class: v < 0 ? "neg" : "pos", style: { left: v < 0 ? (50 - wpct) + "%" : "50%", width: wpct + "%" } }));
      var reps = s("svg", { class: "reps", viewBox: "0 0 120 18", width: 120, height: 18, role: "img", "aria-label": "z чотирьох повторів" },
        s("line", { x1: 60, x2: 60, y1: 1, y2: 17 }),
        cond.wells.map(function (w) {
          var z = D.z_wells[w][idx[d.feature_id]];
          if (z === null) return s("text", { x: 2, y: 13, style: { "font-size": "14px" } }, "немає");
          return s("circle", { class: "rep " + (z < 0 ? "neg" : "pos"), cx: 60 + (z / repMax) * 56, cy: 9, r: 4, "fill-opacity": 0.7 }, s("title", null, w + ": z = " + fmt(z)));
        }));
      return h("tr", null,
        h("td", { class: "num muted", text: String(d.rank) }),
        h("td", null, featCell(featUk(d.feature_id), fm.source_label)),
        h("td", { text: CHANNEL_UK[d.channel] || d.channel }),
        h("td", { class: "num" }, v === null ? val(null) : fmt(v, 1, true)),
        h("td", null, bar),
        h("td", { class: "num" }, d.share === null ? val(null) : pct(d.share * 100)),
        h("td", null, reps));
    });
    var t = h("table", null, h("thead", null, h("tr", null,
      h("th", { class: "num", text: "#" }), h("th", { text: "Ознака" }), h("th", { text: "Канал" }), h("th", { class: "num", text: "Медіанний z" }),
      h("th", { text: "Знак" }), h("th", { class: "num", text: "Частка Σp²" }),
      h("th", null, "4 повтори, z", h("span", { class: "repscale", "aria-label": "шкала точок: від −" + fmt(repMax, 0) + " до +" + fmt(repMax, 0) + ", риска — нуль (рівень DMSO)" },
        h("span", { text: "−" + fmt(repMax, 0) }), h("span", { text: "0" }), h("span", { text: "+" + fmt(repMax, 0) }))))), h("tbody", null, rows));
    return card("Провідні ознаки" + (ch === "all" ? "" : " · " + (CHANNEL_UK[ch] || ch)), h("div", { class: "row" }, signLegend(), exportBtn("drivers_" + cid, function () {
      var out = [["condition_id", "feature_id", "rank", "median_z", "share", "channel", "object", "source_label"]];
      all.forEach(function (d) { out.push([cid, d.feature_id, d.rank, d.median_z, d.share, d.channel, d.object, feat(d.feature_id).source_label]); });
      return out;
    })), h("div", { class: "table-wrap" }, t),
      how("Знак: червоний — вище DMSO, синій — нижче. Частка Σp² описує розмір ефекту, а не причинність і не внесок у класифікацію. Медіана приховує розкид — див. точки повторів: риска посередині — нуль (рівень DMSO), краї шкали підписано в заголовку колонки."),
      figure("profiles", "Теплова карта профілів"), srcLine("analysis/drivers.csv", "z повторів: main/z_wells.csv"));
  }
  function signLegend() {
    return h("div", { class: "scale" }, h("span", null, h("span", { class: "swatch sq neg" }), "синій — нижче DMSO"), h("span", null, h("span", { class: "swatch sq pos" }), "червоний — вище DMSO"));
  }
  // ids and codes of the tables become names; decimals get a comma
  // a finding cites tables as "file:key=value|..." and features as "f176 (Cells, wv4, ..., z=72.72)"
  function evidenceParts(t) { return String(t || "").split("|").map(function (x) { return x.trim(); }).filter(Boolean); }
  function isRef(x) { return /^[\w.]+:\w+=/.test(x); }
  function evidenceRefs(t) { return evidenceParts(t).filter(isRef).map(function (x) { return "analysis/" + x.replace(/^warmup:/, "main/warmup.csv:").replace(/^analysis\/main\//, "main/"); }).join(" · ").replace(/analysis\/main\//g, "main/"); }
  function evidenceText(t) {
    var rest = evidenceParts(t).filter(function (x) { return !isRef(x); }).join(" · ");
    return humanize(rest.replace(/(f\d{3}) \([^)]*?z=(-?[\d.]+)\)/g, function (m, f, z) { return featUk(f) + " (z = " + fmt(Number(z), 1, true) + ")"; })) || "числа з таблиць у рядку «Джерело»";
  }
  function humanize(t) {
    return String(t || "")
      .replace(/\b(piperine|cmpd[123])_ec(20|50|90)\b/g, function (m) { return condLabel(m); })
      .replace(/—\s*signal\b/g, "— відтворюване").replace(/—\s*weak\b/g, "— слабке")
      .replace(/\bfull\b/g, "«повний профіль»").replace(/\bno_counts\b/g, "«без лічильників»")
      .replace(/(\d)\.(\d)/g, "$1,$2");
  }
  var FINDING_RE = /^RMS за рівнями EC20\/EC50\/EC90: ([\d.]+)\/([\d.]+)\/([\d.]+) SD контролю, форма кривої (\w+), перший відтворюваний рівень (\w+)\. Найсильніша умова (\w+): ([\d.]+)% клітин від DMSO, провідний канал (wv\d)\. Пара (.+?)\/(.+?) на (EC\d+): спільних ID (\d+), r=(-?[\d.]+), збіг знаків=([\d.]+|NA) \(K=(\d+)\)\. Найбільша різниця (f\d+): z=(-?[\d.]+)\/(-?[\d.]+)\.$/;
  // the row of findings.csv is one machine line: the same facts in three sentences, names instead of ids
  function findingSentences(x) {
    var m = FINDING_RE.exec(String(x.observation || "").trim());
    if (!m) return null;
    var n = function (v, d) { return fmt(Number(v), d); };
    var ch = CHANNELS.find(function (c) { return c.id === m[8]; });
    var sign = m[14] === "NA" ? "збіг знаків не визначено" : Number(m[14]) === 1 ? "знаки збігаються в усіх спільних" : "знаки збігаються в " + n(Number(m[14]) * 100, 0) + " % спільних";
    return [
      "RMS профілю на EC20, EC50 і EC90: " + n(m[1], 2) + ", " + n(m[2], 2) + " і " + n(m[3], 2) + " SD контролю (" + trendUk(m[4]) + "); перший відтворюваний рівень — " + m[5] + ".",
      "Найсильніша умова — " + condLabel(m[6]) + ": лишається " + n(m[7], 1) + " % клітин від DMSO, провідний канал — " + (ch ? ch.name + " (" + ch.what + ")" : m[8]) + ".",
      "Найближча пара — " + m[9] + " і " + m[10] + " на " + m[11] + ": " + m[12] + " спільних ознак серед " + m[15] + " провідних, r повних профілів " + n(m[13], 2) + ", " + sign + "; найбільше вони розходяться за ознакою «" + featUk(m[16]) + "»: z = " + n(m[17], 2) + " проти " + n(m[18], 2) + "."
    ];
  }
  function findingsCard(comp) {
    var f = findingFor(comp);
    var body = [];
    if (f.length) {
      f.forEach(function (x) {
        var lines = findingSentences(x);
        if (lines) body.push(h("ul", { class: "finding" }, lines.map(function (t) { return h("li", { text: t }); })));
        else body.push(h("p", { class: "reason", text: humanize(x.observation) }));
        body.push(h("details", { class: "how" }, h("summary", { text: "Доказ, альтернатива, обмеження" }), h("dl", { class: "dl" },
          h("dt", { text: "Доказ" }), h("dd", { class: "small", style: { "font-weight": 400 } }, evidenceText(x.evidence), srcLine(evidenceRefs(x.evidence))),
          h("dt", { text: "Альтернатива" }), h("dd", { style: { "font-weight": 400 }, text: humanize(x.alternative) }),
          h("dt", { text: "Обмеження" }), h("dd", { style: { "font-weight": 400 }, text: humanize(x.limitation) }))));
      });
    } else {
      body.push(h("p", { class: "callout gray", text: "Висновків аналізу для цієї сполуки ще не передано." }));
    }
    return card("Висновки з таблиць аналізу", null, body, srcLine("analysis/findings.csv"));
  }
  // ---- short reading of the interpretation document: figures come from the tables of the run, wording from the document
  function condOf(comp, ec) { return condById[comp + "_" + ec.toLowerCase()]; }
  function topChannel(cid) {
    var rows = channelRows(cid).filter(function (r) { return r.share !== null && r.share !== undefined; });
    if (!rows.length) return null;
    var r = rows.reduce(function (a, b) { return b.share > a.share ? b : a; });
    return { name: CHANNEL_UK[r.channel] || r.channel, pct: fmt(r.share * 100, 0) };
  }
  function interpretationCard(comp) {
    if (!D.interpretation) return card("Біологічна інтерпретація", null, h("p", { class: "callout gray", text: "Документа з інтерпретацією для 4T1 у цій збірці немає. Без нього висновки вище — лише опис даних." }));
    var X = D.derived || {}, sh = X.shared, den = X.density;
    var p90 = function (c) { var x = condOf(c, "EC90"); return x && x.count_pct_dmso !== null ? fmt(x.count_pct_dmso, 0) + " %" : "—"; };
    var chan = function (c) { var t = topChannel(c + "_ec90"); return t ? t.name + " (" + t.pct + " % на EC90)" : "—"; };
    var pair = (D.overlap || []).find(function (r) { return r.ec === "EC50" && r.k === 5 && [r.a, r.b].sort().join("|") === "cmpd1|piperine"; });
    var lines = {
      piperine: "провідний канал — " + chan("piperine") + " за порівняно збереженої чисельності: на EC90 лишається " + p90("piperine") + " ядер. Що саме змінюється — актин, апарат Гольджі чи мембрана, — канал не розрізняє.",
      cmpd1: "провідний канал — " + chan("cmpd1") + ", головним чином меншає площа ядра." + (pair && pair.profile_r !== null ? " На EC50 профіль майже збігається з Piperine (r = " + fmt(pair.profile_r, 2) + "), тобто на цьому рівні речовини не розрізнити." : ""),
      cmpd2: "найбільша втрата ядер: на EC90 лишається " + p90("cmpd2") + ", тож профіль описує малу частку клітин, що вижила.",
      cmpd3: "RMS найбільший на EC50, а не на EC90; на EC90 лишається " + p90("cmpd3") + " ядер. Можливо, це клітини, найменше зачеплені речовиною."
    };
    var common = h("div", { class: "ipart" }, h("h3", { text: "1. Спільне для чотирьох сполук" }),
      h("p", null, "На сильних рівнях повторюються три зміни: площа ядра меншає, неоднорідність сірого в ядрі меншає, інтенсивність клітини до фону в каналі RNA зростає" + (sh ? " (усі три серед п'яти провідних ознак у " + sh.n_pairs + " з " + sh.of + " пар сполук)" : "") + ". Тобто ядро менше й однорідніше, а тіло клітини яскравіше."),
      h("p", null, "Можливі пояснення: загальна відповідь на стрес (клітини стискаються й округлюються), відбір клітин, що вижили й не відкріпилися, або інша сегментація у щільному контролі порівняно з розрідженою лункою. За одним планшетом їх не розрізнити."));
    var per = h("div", { class: "ipart" }, h("h3", { text: "2. За сполуками" }),
      h("ul", { class: "icomp" }, compounds.map(function (c) { return h("li", { class: c.id === comp ? "cur" : null }, h("b", { text: c.label + ": " }), lines[c.id] || ""); })));
    var dens = h("div", { class: "ipart" }, h("h3", { text: "3. Зв'язок із числом ядер" }),
      h("p", null, den ? "У " + den.gt_05 + " із " + den.n + " відібраних ознак модуль кореляції з числом ядер вищий за 0,5, у " + den.gt_07 + " — вищий за 0,7 (за " + den.n_wells + " лунками). Вилучення прямих лічильників не усуває впливу щільності."
        : "Таблиці кореляцій ознак із числом ядер у цьому прогоні немає."));
    var split = h("div", { class: "ipart" }, h("h3", { text: "4. Що тут спостереження, а що гіпотеза" }),
      h("p", null, h("b", { text: "Спостереження: " }), "величини RMS, частки каналів, спільні провідні ознаки, число ядер і кореляції з ним — це числа з таблиць."),
      h("p", null, h("b", { text: "Гіпотези: " }), "усі пояснення причин — стрес, відбір клітин, сегментація, конденсація хроматину. Механізму жодної зі сполук ці дані не встановлюють: один планшет, чотири технічні повтори, немає референсів із відомим механізмом на 4T1."));
    return card("Біологічна інтерпретація", null, h("div", { class: "interp4" }, common, per, dens, split),
      srcLine("повний документ: " + D.interpretation.source, "analysis/channels.csv", "analysis/overlap.csv", den ? den.source : null));
  }
  // **bold** and `code` inside a line; everything else stays plain text
  function inline(el, text) {
    String(text).split(/(\*\*[^*]+\*\*|`[^`]+`)/).forEach(function (part) {
      if (/^\*\*.+\*\*$/.test(part)) el.appendChild(h("b", { text: part.slice(2, -2) }));
      else if (/^`.+`$/.test(part)) el.appendChild(h("code", { text: part.slice(1, -1) }));
      else if (part) el.appendChild(document.createTextNode(part));
    });
    return el;
  }
  function markdown(text) {
    var root = h("div", { class: "md" });
    var list = null;
    text.split(/\r?\n/).forEach(function (line) {
      var m;
      if ((m = /^(#{1,3})\s+(.*)$/.exec(line))) { list = null; root.appendChild(inline(h("h" + (m[1].length + 1)), m[2])); }
      else if ((m = /^\s*[-*]\s+(.*)$/.exec(line))) { if (!list) { list = h("ul"); root.appendChild(list); } list.appendChild(inline(h("li"), m[1])); }
      else if (line.trim()) { list = null; root.appendChild(inline(h("p"), line)); }
      else list = null;
    });
    return root;
  }

  // ---------------------------------------------------------------- compare
  function renderCompare(root) {
    var c = state.cmp;
    root.appendChild(viewHead("compare", "Порівняння двох сполук",
      "Дві різні сполуки на одному EC: спільні провідні ознаки, індекс Жаккара для K = 5 і 10, узгодженість знаків і кореляція повних профілів."));
    if (!hasAnalysis || !D.overlap) { root.appendChild(empty("Немає analysis/overlap.csv", "Порівняння з'явиться після передачі результатів аналізу.")); return; }
    root.appendChild(h("div", { class: "toolbar" },
      seg("Сполука A", compOptions(c.b), c.a, function (v) { c.a = v; render(); }),
      h("button", { type: "button", class: "btn", title: "Поміняти A і B місцями", onclick: function () { var t = c.a; c.a = c.b; c.b = t; render(); } }, icon("swap"), "Поміняти"),
      seg("Сполука B", compOptions(c.a), c.b, function (v) { c.b = v; render(); }),
      seg("EC", ECS.map(function (e) { return { value: e, label: e }; }), c.ec, function (v) { c.ec = v; render(); }),
      seg("K провідних", [{ value: 5, label: "K = 5" }, { value: 10, label: "K = 10" }], c.k, function (v) { c.k = v; render(); })));
    var row = D.overlap.find(function (r) { return r.ec === c.ec && r.k === c.k && ((r.a === c.a && r.b === c.b) || (r.a === c.b && r.b === c.a)); });
    if (!row) { root.appendChild(empty("Рядок пари не знайдено", "У overlap.csv немає пари " + compLabel[c.a] + " / " + compLabel[c.b] + " для " + c.ec + ", K = " + c.k + ".")); return; }
    var ca = c.a + "_" + c.ec.toLowerCase(), cb = c.b + "_" + c.ec.toLowerCase();
    root.appendChild(h("div", { class: "card-head hero-head" }, h("h2", { text: "Метрики пари · " + compLabel[c.a] + " і " + compLabel[c.b] + " на " + c.ec })));
    root.appendChild(hero([
      kpi("Індекс Жаккара", val(row.jaccard, 2), "K = " + row.k),
      kpi("Спільних ознак", h("span", null, String(row.n_common), h("span", { class: "of", text: " з " + row.n_union })), "перетин / об'єднання"),
      kpi("Однаковий знак", row.sign_agreement === null ? val(null) : pct(row.sign_agreement * 100, 0), row.n_common ? "серед спільних" : "перетин порожній"),
      kpi("r повних профілів", val(row.profile_r, 2), "Пірсон, усі F")], null, 0));
    var hasNa = [row.jaccard, row.sign_agreement, row.profile_r].some(function (x) { return x === null || x === undefined; });
    if (hasNa && row.reason) root.appendChild(h("p", { class: "callout gray", style: { "margin-bottom": "1.1rem" }, text: "Чому немає значення: " + (row.reason === "empty_intersection" ? "перетин порожній" : roundNote(row.reason)) }));
    var grid = h("div", { class: "grid cols-2" });
    grid.appendChild(card("Теплова карта провідних ознак", h("div", { class: "row" }, signLegend(),
      svgExportBtn("compare_" + c.ec, function () { return document.querySelector(".cmp-heat"); })), pairHeat(ca, cb, row),
      srcLine("analysis/overlap.csv, рядок " + row.ec + " · " + row.a + " / " + row.b + " · K = " + row.k, row.reason && !hasNa ? "примітка: " + roundNote(row.reason) : null)));
    var side = h("div", { class: "stack" });
    side.appendChild(card("Спільні ознаки", h("span", { class: "muted small", text: row.n_common + " з " + row.n_union }),
      row.common_ids.length
        ? h("table", { class: "small" }, h("tbody", null, row.common_ids.map(function (f) { return h("tr", null, h("td", null, featCell(featUk(f), feat(f).source_label))); })))
        : h("p", { class: "callout gray", text: "Перетин порожній: узгодженість знаків не визначена; це не нуль." })));
    var fig = figure("overlap", "Рисунок перетинів");
    if (fig) side.appendChild(h("div", { class: "card" }, fig));
    grid.appendChild(side);
    root.appendChild(grid);
    root.appendChild(limit("Ранг залежить від K. Однакові ознаки можуть змінюватися в протилежних напрямках. Пари на одному планшеті — не незалежна валідація."));
  }
  function pairHeat(ca, cb, row) {
    var k = state.cmp.k;
    var topA = (D.drivers[ca] || []).slice(0, k).map(function (d) { return d.feature_id; });
    var topB = (D.drivers[cb] || []).slice(0, k).map(function (d) { return d.feature_id; });
    var common = row.common_ids.slice();
    var seen = {};
    var list = [];
    common.concat(topA, topB).forEach(function (f) { if (!seen[f]) { seen[f] = 1; list.push(f); } });
    var idx = {};
    D.F.forEach(function (f, i) { idx[f] = i; });
    var pa = D.profiles[ca], pb = D.profiles[cb];
    var m = 1e-9;
    list.forEach(function (f) { [pa[idx[f]], pb[idx[f]]].forEach(function (v) { if (v !== null) m = Math.max(m, Math.abs(v)); }); });
    var rowH = 44, lw = 420, cw = 104, top = 36;
    var W = lw + cw * 2 + 140, H = top + list.length * rowH + 8;
    var svg = s("svg", { class: "heat cmp-heat", viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": "Теплова карта: " + list.length + " ознак, дві сполуки" });
    svg.appendChild(hatchDefs());
    [[ca, state.cmp.a], [cb, state.cmp.b]].forEach(function (p, j) {
      svg.appendChild(s("text", { class: "hh", x: lw + j * cw + cw / 2, y: 22, "text-anchor": "middle" }, compLabel[p[1]]));
    });
    svg.appendChild(s("text", { class: "hh", x: lw + 2 * cw + 12, y: 22 }, "спільна · знак"));
    list.forEach(function (f, i) {
      var y = top + i * rowH;
      var isCommon = common.indexOf(f) >= 0;
      svgFeat(svg, lw - 10, y + 18, featUk(f), feat(f).source_label, 50);
      [pa[idx[f]], pb[idx[f]]].forEach(function (v, j) {
        svg.appendChild(s("rect", { class: "hcell", x: lw + j * cw + 3, y: y + 3, width: cw - 6, height: rowH - 6, rx: 6, fill: zColor(v, m), tabindex: "0" },
          s("title", null, featUk(f) + ": z = " + (fmt(v) || "немає"))));
        svg.appendChild(s("text", { x: lw + j * cw + cw / 2, y: y + rowH / 2 + 5, "text-anchor": "middle", style: { fill: INK, "font-weight": 700 } }, v === null ? "немає" : fmt(v, 1, true)));
      });
      var mark = "";
      if (isCommon) {
        var a = pa[idx[f]], b = pb[idx[f]];
        mark = a === null || b === null ? "● NA" : (a > 0) === (b > 0) ? "● однаковий" : "● протилежний";
      }
      svg.appendChild(s("text", { class: isCommon ? "hh" : "dimt", x: lw + 2 * cw + 12, y: y + 19 }, isCommon ? mark : (topA.indexOf(f) >= 0 ? "лише A" : "лише B")));
    });
    return svg;
  }
  function truncate(t, n) { return t.length > n ? t.slice(0, n - 1) + "…" : t; }

  // -------------------------------------------------------------- challenge
  var METHOD_INFO = {
    count: { title: "Число ядер", rule: "Відстань між % ядер від DMSO випадку та еталона, п. п. Шкалу розвернуто: довша смужка — менша відстань.", unit: "відстань, п. п.", lowerBetter: true },
    full: { title: "Повний профіль", rule: "Кореляція Пірсона з еталоном за всіма ознаками. Довша смужка — більша кореляція.", unit: "r Пірсона", lowerBetter: false },
    no_counts: { title: "Без лічильників", rule: "Як повний профіль, але без двох ознак-лічильників (число ядер і клітин). Довша смужка — більша кореляція.", unit: "r Пірсона", lowerBetter: false }
  };
  function decodeReveal() {
    if (state.ch.data) return state.ch.data;
    var bin = atob(D.challenge.reveal);
    var bytes = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    state.ch.data = JSON.parse(new TextDecoder().decode(bytes));
    return state.ch.data;
  }
  function renderChallenge(root) {
    root.appendChild(viewHead("challenge", "Розрізнюваність",
      "Чи можна назвати сполуку за профілем на рівні EC, якого метод не бачив. Один рівень EC відкладаємо, з двох інших будуємо еталони чотирьох сполук і називаємо найближчу. Так 12 разів, трьома методами."));
    if (!hasAnalysis || !D.challenge) { root.appendChild(empty("Немає analysis/validation.csv", "Розділ з'явиться, коли в прогоні буде таблиця з 36 відповідями методів.")); return; }
    var ch = state.ch;
    var rv = decodeReveal();
    append(root, tallyRow(rv));
    root.appendChild(gap());
    root.appendChild(outcomeGrid(rv));
    var cc = corrCard();
    if (cc) { root.appendChild(gap()); root.appendChild(cc); }
    root.appendChild(gap());
    var r = rv.cards.find(function (x) { return x.n === ch.card; }) || rv.cards[0];
    var cd = D.challenge.cards.find(function (x) { return x.n === r.n; });
    var det = h("details", { class: "card casebox", open: ch.open ? true : null },
      h("summary", { text: "Оцінки окремого випадку: " + condLabel(r.condition_id) + " (обирається рядком таблиці вище)" }),
      h("p", { class: "muted small", style: { margin: ".5rem 0 .8rem" }, text: "Відкладений рівень " + cd.heldout_ec + "; еталони побудовано з двох інших рівнів EC. У кожному методі чотири оцінки, довша смужка — ближче до еталона." }),
      h("div", { class: "methods3" }, METHODS.map(function (m) { return methodPanel(m, cd.methods[m], r.methods[m]); })),
      how("Порядок оцінок завжди Piperine, Cmpd 1, Cmpd 2, Cmpd 3. Відрив — різниця між найкращою і другою оцінкою, це не ймовірність. Довжина смужки лише показує число поруч: для числа ядер — найбільша відстань випадку мінус відстань до еталона, для профілів — r від −1 до 1."));
    det.addEventListener("toggle", function () { ch.open = det.open; });
    root.appendChild(det);
    root.appendChild(limit("Вгадування навмання в середньому дає " + CHANCE + " з 12; один випадок — це 1 з 12. Оцінка стосується перенесення між рівнями EC цього одного планшета; 48 лунок — технічні повтори, тому тест значущості не будуємо."));
  }
  function methodPanel(m, d, rv) {
    var info = METHOD_INFO[m];
    var vals = d.scores.filter(function (v) { return v !== null; });
    var lo = info.lowerBetter ? 0 : -1, hi = info.lowerBetter ? Math.max.apply(null, vals.concat([1e-9])) : 1;
    var bars = h("div", { class: "scorebars" });
    compounds.forEach(function (c, i) {
      var v = d.scores[i];
      var best = !d.abstained && d.predicted === c.id;
      // one reading for all three panels: longer bar = closer to the reference
      var w = v === null ? 0 : info.lowerBetter ? (1 - (v - lo) / (hi - lo)) * 100 : ((v - lo) / (hi - lo)) * 100;
      var rowCls = best ? "best" : "";
      bars.appendChild(h("span", { class: rowCls, text: c.label }));
      bars.appendChild(h("span", { class: rowCls }, h("span", { class: "track", style: { display: "block" } }, h("i", { style: { left: "0", width: Math.max(0, Math.min(100, w)) + "%" } }))));
      bars.appendChild(h("span", { class: "num " + rowCls }, v === null ? val(null) : fmt(v, info.lowerBetter ? 1 : 2)));
    });
    var pred = d.abstained ? h("div", { class: "pred" }, badge("abstain", "відмова"))
      : h("div", { class: "pred", text: "Прогноз: " + compLabel[d.predicted] });
    return h("div", { class: "method" },
      h("h3", null, h("span", { text: info.title }), h("span", { class: "muted small", text: info.unit })),
      h("p", { class: "rule", text: info.rule }), bars, pred,
      h("p", { class: "muted small", style: { "margin-top": ".25rem" } }, "відрив = ", d.gap === null ? val(null) : fmt(d.gap, info.lowerBetter ? 1 : 2), " (не ймовірність)"),
      rv ? h("p", { style: { "margin-top": ".35rem" } }, statusBadge(rv.status), rv.reason ? h("span", { class: "muted small", text: "  " + roundNote(rv.reason) }) : null) : null);
  }
  // correct answers of each method out of 12 against the chance level
  var METHOD_NOTE = { count: "лише число ядер у відсотках від DMSO", full: "усі " + D.F.length + " ознак профілю", no_counts: "профіль без двох ознак-лічильників" };
  function tallyRow(rv) {
    var t = rv.tally;
    return [h("div", { class: "card-head hero-head" }, h("h2", { text: "Правильних назв сполуки з 12" }), h("span", { class: "muted small", text: "вгадування навмання дає в середньому " + CHANCE + " з 12" })),
      h("div", { class: "tally kpis hero n3" }, METHODS.map(function (m) {
        var x = t.methods[m];
        return h("div", { class: "kpi" }, h("div", { class: "v" }, String(x.correct), h("span", { class: "of", text: " з " + x.total })),
          h("div", { class: "l", text: METHOD_INFO[m].title }),
          h("div", { class: "s", text: METHOD_NOTE[m] + " · неправильно " + (x.total - x.correct) }));
      }))];
  }
  function outcomeGrid(rv) {
    var t = rv.tally;
    var order = compounds.map(function (c) { return c.id; });
    var cards = rv.cards.slice().sort(function (a, b) {
      var ca = condById[a.condition_id], cb = condById[b.condition_id];
      return order.indexOf(ca.compound_id) - order.indexOf(cb.compound_id) || ECS.indexOf(ca.ec) - ECS.indexOf(cb.ec);
    });
    function pick(n) { state.ch.card = n; state.ch.open = true; render(); focusSel(".outcome-grid tr[aria-selected='true']"); }
    var rows = cards.map(function (r) {
      var cd = D.challenge.cards.find(function (x) { return x.n === r.n; });
      return h("tr", {
        class: "clickable", tabindex: "0", "aria-selected": state.ch.card === r.n ? "true" : "false",
        onclick: function () { pick(r.n); },
        onkeydown: function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(r.n); } }
      },
        h("td", null, h("b", { text: compLabel[r.truth] })),
        h("td", { text: cd.heldout_ec }),
        METHODS.map(function (m) {
          var p = cd.methods[m];
          return h("td", null, h("div", { class: "row" }, statusBadge(r.methods[m].status), h("span", { class: "muted small", text: p.abstained ? "без відповіді" : "названо: " + compLabel[p.predicted] })));
        }));
    });
    var table = h("table", { class: "outcome-grid" }, h("thead", null, h("tr", null,
      h("th", { text: "Справжня сполука" }), h("th", { text: "Відкладений EC" }),
      METHODS.map(function (m) { return h("th", { text: METHOD_INFO[m].title }); }))), h("tbody", null, rows));
    var p = t.count_vs_no_counts;
    var agree = (D.derived || {}).methods || {};
    return card("12 відкладених випадків × 3 методи", exportBtn("vidkladeni_vypadky", function () {
      var out = [["випадок", "умова", "справжня сполука", "відкладений EC", "метод", "названо", "результат"]];
      cards.forEach(function (r) {
        var cd = D.challenge.cards.find(function (x) { return x.n === r.n; });
        METHODS.forEach(function (m) { out.push([r.n, condLabel(r.condition_id), compLabel[r.truth], cd.heldout_ec, METHOD_INFO[m].title, cd.methods[m].abstained ? "" : compLabel[cd.methods[m].predicted], r.methods[m].status === "correct" ? "правильно" : "неправильно"]); });
      });
      return out;
    }),
      h("div", { class: "table-wrap" }, table),
      h("p", { class: "stat", style: { "margin-top": ".7rem" } }, "Число ядер і «без лічильників»: обидва правильні в ", h("b", { text: String(p.both_correct) }), ", лише число ядер у ", h("b", { text: String(p.only_count) }),
        ", лише «без лічильників» в ", h("b", { text: String(p.only_no_counts) }), ", обидва неправильні в ", h("b", { text: String(p.both_wrong) }), " з 12 випадків."),
      figure("validation", "Рисунок перевірки з етапу аналізу"),
      srcLine("analysis/validation.csv", "підсумки пораховано з її рядків під час збирання сторінки"));
  }

  // ------------------------------------------------------------- validation
  // one shape per left-out DMSO well, so a mark is readable without hovering
  var OMIT_SHAPE = {
    B02: ["circle", { cx: 8, cy: 8, r: 5.5 }],
    B03: ["rect", { x: 3, y: 3, width: 10, height: 10, rx: 1 }],
    B04: ["path", { d: "M8 1.6 L14.4 8 L8 14.4 L1.6 8 Z" }],
    B05: ["path", { d: "M8 2.2 L14.6 13.4 H1.4 Z" }]
  };
  function omitMark(w, cls, attrs) {
    var sh = OMIT_SHAPE[w] || OMIT_SHAPE.B02;
    var a = { class: "omark " + (cls || ""), viewBox: "0 0 16 16", "aria-hidden": "true" };
    Object.keys(attrs || {}).forEach(function (k) { a[k] = attrs[k]; });
    return s("svg", a, s(sh[0], sh[1]));
  }
  function renderValidation(root) {
    var sh = (D.derived || {}).sens_shift;
    var has = hasAnalysis && D.sensitivity;
    var summary = has ? D.sensitivity.summary : null;
    var kept = summary && summary.length ? Math.min.apply(null, summary.map(function (x) { return x.unchanged; })) : null;
    var title = !has ? "Стійкість до вибору контролю"
      : (kept !== null ? "Порядок доз зберігся в " + kept + " з 4 перерахунків" : "Порядок доз після заміни контролю") +
        (sh && sh.max_ratio !== null ? ", а величина RMS змінюється до " + fmt(sh.max_ratio, 1) + " раза" : "");
    root.appendChild(viewHead("validation", title,
      "Почергово вилучаємо одну з чотирьох лунок DMSO з центру і SD; набір ознак фіксований. Порядок рівнів EC за RMS — стійкий висновок, сама величина RMS — ні: вона залежить від того, які лунки DMSO в контролі."));
    if (!has) { root.appendChild(empty("Немає analysis/sensitivity.csv", "Розділ з'явиться після передачі результатів аналізу.")); return; }
    var v = state.val;
    var rows = D.sensitivity.rows;
    var na = rows.filter(function (r) { return !r.valid; });
    var omits = OMITS;
    var opts = [{ value: "none", label: "Усі 4 DMSO" }].concat(omits.map(function (w) { return { value: w, label: "Без " + w }; }));
    root.appendChild(h("div", { class: "toolbar" }, seg("Варіант контролю", opts, v.omit, function (x) { v.omit = x; render(); }),
      seg("Шкала осі", [{ value: "lin", label: "Лінійна" }, { value: "sqrt", label: "Стиснута (√)", title: "Корінь із RMS: великі значення не стискають решту" }], v.scale, function (x) { v.scale = x; render(); }),
      h("span", { class: "spacer" }), exportBtn("sensitivity", function () {
        var out = [["condition_id", "omitted_well", "rms", "valid", "reason", "rms_original"]];
        rows.forEach(function (r) { out.push([r.condition_id, r.omitted_well, r.rms, r.valid ? 1 : 0, r.reason, condById[r.condition_id].rms]); });
        return out;
      })));
    if (sh && sh.largest_well) {
      var pw = sh.per_well;
      var rest = omits.filter(function (w) { return w !== sh.largest_well && pw[w]; }).map(function (w) { return "без " + w + " — у " + fmt(pw[w].median_ratio, 2); });
      root.appendChild(h("p", { class: "callout warn shift", role: "note" }, h("b", { text: "Найбільший зсув дає вилучення " + sh.largest_well + ". " }),
        (b02Sentence() ? b02Sentence() + " " : "") + "Воно змінює RMS найсильніше в " + sh.largest_n + " з " + sh.n_conditions + " умов: перерахований RMS більший за вихідний у " + fmt(pw[sh.largest_well].median_ratio, 2) + " раза (медіана), найбільше — у " + fmt(sh.max_ratio, 2) + " раза (" + condLabel(sh.max_condition) + ", без " + sh.max_well + "). Для порівняння, медіани інших варіантів: " + rest.join(", ") + ".",
        h("span", { class: "srcin", text: " Джерело: " + sh.source })));
    }
    var maxR = Math.max.apply(null, rows.map(function (r) { return r.rms || 0; }).concat(D.conditions.map(function (c) { return c.rms || 0; }), [1e-9]));
    var step = [1, 2, 5, 10, 20, 25, 50, 100].find(function (x) { return maxR / x <= 7; }) || Math.ceil(maxR / 7);
    var top = Math.ceil(maxR / step) * step;
    var ticks = [];
    if (v.scale === "sqrt") ticks = [0, 1, 2, 5, 10, 20, 40, 60, 100, 200].filter(function (x) { return x <= top; });
    else for (var t = 0; t <= top + 1e-9; t += step) ticks.push(t);
    function pos(x) {
      var f = Math.max(0, x) / top;
      return ((v.scale === "sqrt" ? Math.sqrt(f) : f) * 100) + "%";
    }
    function axis(cid, orig) {
      var ax = h("div", { class: "sens-axis", role: "img" });
      var label = [condLabel(cid) + ": вихідний RMS " + (fmt(orig, 2) || "немає")];
      ticks.forEach(function (x) { if (x > 0) ax.appendChild(h("i", { class: "gl", style: { left: pos(x) } })); });
      if (orig !== null && orig !== undefined) ax.appendChild(h("i", { class: "orig", style: { left: pos(orig) }, title: "вихідний RMS, усі 4 DMSO: " + fmt(orig, 2) }));
      omits.forEach(function (w) {
        var r = rows.find(function (x) { return x.condition_id === cid && x.omitted_well === w; });
        var cur = v.omit === w;
        if (!r || !r.valid) {
          label.push("без " + w + ": NA");
          if (cur) ax.appendChild(h("span", { class: "nax na", text: "немає · " + (r ? roundNote(r.reason) : "немає рядка") }));
          return;
        }
        label.push("без " + w + ": " + fmt(r.rms, 2));
        var m = omitMark(w, "alt" + (cur ? " cur" : ""), { style: "left:" + pos(r.rms) });
        m.appendChild(s("title", null, "вилучено " + w + ": RMS " + fmt(r.rms, 2) + (orig ? ", у " + fmt(r.rms / orig, 2) + " раза від вихідного " + fmt(orig, 2) : "")));
        ax.appendChild(m);
      });
      ax.setAttribute("aria-label", label.join("; "));
      return ax;
    }
    var body = h("div", { class: "sens-list" },
      h("div", { class: "sens-head" }, h("span", { text: "Умова" }),
        h("div", { class: "sens-ticks", "aria-hidden": "true" }, ticks.map(function (x) { return h("span", { style: { left: pos(x) }, text: fmt(x, 0) }); })),
        h("span", { class: "num", text: "вихідний" }), h("span", { class: "num", text: v.omit === "none" ? "перерахунки, мін–макс" : "без " + v.omit })));
    compounds.forEach(function (c) {
      var sr = summary ? summary.find(function (x) { return x.compound === c.id; }) : null;
      var d = (D.dose || []).find(function (x) { return x.compound === c.id; });
      var ord = sr ? "порядок доз без змін у " + sr.unchanged + " з 4 перерахунків" + (sr.changed ? " · змінився в " + sr.changed : "") + (sr.unknown ? " · невизначено в " + sr.unknown : "") : "висновку про порядок доз немає";
      body.appendChild(h("div", { class: "sens-grp" }, h("span", { text: c.label }), h("span", { class: "ord", text: ord + (d ? " · тренд RMS: " + trendUk(d.trend) : "") })));
      ECS.forEach(function (e) {
        var cid = c.id + "_" + e.toLowerCase();
        var orig = condById[cid].rms;
        var alts = rows.filter(function (r) { return r.condition_id === cid && r.valid; }).map(function (r) { return r.rms; });
        var pick = v.omit === "none" ? null : rows.find(function (r) { return r.condition_id === cid && r.omitted_well === v.omit; });
        var right = v.omit === "none"
          ? (alts.length ? fmt(Math.min.apply(null, alts), 2) + "–" + fmt(Math.max.apply(null, alts), 2) : "немає")
          : (pick && pick.valid ? fmt(pick.rms, 2) : "немає");
        body.appendChild(h("div", { class: "sens-row" }, h("span", { text: e }), axis(cid, orig),
          h("span", { class: "num", title: "вихідний RMS" }, val(orig, 2)),
          h("span", { class: "rng", title: "перераховані RMS", text: right })));
      });
    });
    var key = h("div", { class: "sens-key" },
      h("span", null, h("i", { class: "k-orig" }), "вихідний RMS, усі 4 DMSO"),
      omits.map(function (w) { return h("span", null, omitMark(w, "key" + (v.omit === w ? " cur" : "")), "вилучено " + w); }),
      h("span", { class: "muted", text: "зафарбований знак — обраний варіант" }));
    var naNote = na.length
      ? h("div", { class: "callout gray", style: { "margin-top": ".8rem" } }, h("b", { text: "NA у перерахунку: " + na.length + " з " + rows.length + ". " }),
        na.map(function (r, i) { return (i ? "; " : "") + condLabel(r.condition_id) + " без " + r.omitted_well + " (" + roundNote(r.reason) + ")"; }).join(""))
      : null;
    root.appendChild(card("RMS після вилучення однієї лунки DMSO", key, body, naNote,
      how("Шкала RMS спільна для всіх 12 умов; у стиснутій шкалі відстань пропорційна кореню з RMS, підписи поділок лишаються в одиницях RMS. Знак збоку від риски — зміна величини RMS; порядок доз оцінено в таблицях аналізу, інтерфейс його не класифікує." + (na.length ? "" : " Усі " + rows.length + " перерахунків визначені.")),
      srcLine("analysis/sensitivity.csv (" + rows.length + " значень)", summary ? "порядок доз: analysis/sensitivity_summary.json" : "analysis/sensitivity_summary.json ще не передано", "вихідний RMS: main/warmup.csv")));
    root.appendChild(limit("Це чутливість до вибору контролю, а не довірчий інтервал. Чотири варіанти мають спільні три лунки DMSO."));
  }

  // ------------------------------------------------------------------ bonus
  var SRC = ["LINCS", "JUMP"];
  var CHANCE = 3; // expected correct of 12 for an equal-probability guess among 4 compounds
  var PRIMARY = "triplet";
  var PRIMARY_CUT = "2/3";
  var CUTS = ["1/2", "2/3", "3/4"];
  var STANCE_UK = { leading: "провідна гіпотеза", main_alternative: "головна альтернатива", disfavoured: "менш підтримується, не відхилено формально", unresolved: "не вирішено" };
  var STANCE_SHORT = { leading: "провідна", main_alternative: "альтернатива", disfavoured: "менш підтримується", unresolved: "не вирішено" };
  var CONF_UK = { low: "низька", moderate: "помірна", high: "висока" };
  var RELATION_UK = { support: "підтримка", conflict: "протиріччя", mixed: "змішано", unmapped: "немає відповідника" };
  var DIR_UK = { up: "↑ вище", down: "↓ нижче", flat: "· без зміни" };
  var KEY_FEATURES = ["x001", "x002", "x003", "x004", "x006"];
  // channels of the bonus file: only the ones its documentation names
  var BONUS_CHANNEL_UK = { wv1: "DNA", wv3: "RNA", wv4: "AGP", wv5: "Mito" };
  function bfeatUk(f) { return labelUk(bfeat(f), BONUS_CHANNEL_UK); }
  var BO_SECTIONS = [
    { id: "summary", title: "Підсумок" },
    { id: "experiment", title: "Експеримент X" },
    { id: "joint", title: "Спільний патерн" },
    { id: "compounds", title: "Сполуки і дози" },
    { id: "args", title: "За і проти" },
    { id: "cvd", title: "Лідер проти альтернативи" },
    { id: "robust", title: "Стійкість" },
    { id: "limits", title: "Обмеження і метод" }
  ];
  var PATTERN_INFO = {
    triplet: ["Основний патерн", "в одній лунці: площа ядра більша, середня інтенсивність ДНК нижча, площа клітини більша"],
    with_max: ["+ максимум ДНК", "основний патерн, і максимальна інтенсивність ДНК теж нижча"],
    outside_pair: ["Поза діапазоном DMSO · пара", "площа ядра вище максимуму, середня інтенсивність ДНК нижче мінімуму DMSO цього планшета"],
    outside_triplet: ["Поза діапазоном DMSO · трійка", "та сама пара, і площа клітини вище максимуму DMSO планшета"],
    count_70_100: ["Лічильник 70–100 %", "описово: лунка зберігає 70–100 % ядер DMSO планшета"],
    count_60_110: ["Лічильник 60–110 %", "описово: лунка зберігає 60–110 % ядер DMSO планшета"],
    dna_up: ["Інтенсивність ДНК вища", "описово: середня інтенсивність ДНК вища за DMSO"],
    max_dna_up: ["Максимум ДНК вищий", "описово: максимальна інтенсивність ДНК вища за DMSO"],
    small_cell: ["Клітина менша", "описово: площа клітини менша за DMSO"]
  };
  var CORE_PATTERNS = ["triplet", "with_max", "outside_pair", "outside_triplet"];
  var _bj = null;

  function patternInfo(p) {
    var m = /^pair_sd_(.+)$/.exec(p);
    if (m) return ["Пара ≥ " + String(m[1]).replace(".", ",") + " SD", "площа ядра ≥ +" + String(m[1]).replace(".", ",") + " SD і середня інтенсивність ДНК ≤ −" + String(m[1]).replace(".", ",") + " SD від середнього DMSO планшета"];
    return PATTERN_INFO[p] || [p, "показник без опису в інтерфейсі"];
  }
  function patternRank(p) {
    var i = CORE_PATTERNS.indexOf(p);
    if (i >= 0) return [0, i];
    var m = /^pair_sd_(.+)$/.exec(p);
    if (m) return [1, Number(m[1])];
    return [2, Object.keys(PATTERN_INFO).indexOf(p)];
  }
  function sumKey(edge, scope, cls, sub, ds, pat, unit, cut) {
    return [edge, scope, cls, sub, ds, pat, unit, cut].join("|");
  }
  function objs(t) {
    return t.rows.map(function (r) { var o = {}; t.cols.forEach(function (c, i) { o[c] = r[i]; }); return o; });
  }
  function bj() {
    if (_bj) return _bj;
    var j = D.bonus.joint;
    _bj = { sum: objs(j.summary), comp: objs(j.compounds), sens: objs(j.sensitivity), idx: {}, patterns: [] };
    var seen = {};
    _bj.sum.forEach(function (r) {
      _bj.idx[sumKey(r.edge_rule, r.scope, r.class_id, r.subgroup, r.dataset, r.pattern, r.unit, r.cutoff)] = r;
      if (r.scope === "class" && r.unit === "well" && !seen[r.pattern]) { seen[r.pattern] = 1; _bj.patterns.push(r.pattern); }
    });
    _bj.patterns.sort(function (a, b) { var x = patternRank(a), y = patternRank(b); return x[0] - y[0] || x[1] - y[1]; });
    return _bj;
  }
  function S(edge, cls, ds, pat, unit, cut) {
    return bj().idx[sumKey(edge, "class", cls, "", ds, pat, unit, cut || "")] || null;
  }
  function SG(edge, cls, sub, ds, pat, unit, cut) {
    return bj().idx[sumKey(edge, "subgroup", cls, sub, ds, pat, unit, cut || "")] || null;
  }
  function clsTitle(c) { return c + " · " + (CLASS_NAMES[c] || ""); }
  function classIds() { return Object.keys(CLASS_NAMES); }
  function pctTxt(v, d) { return v === null || v === undefined ? "немає" : fmt(v, d === undefined ? 1 : d) + " %"; }
  function sourceCell(ds) {
    var s = (D.bonus.sources || []).find(function (x) { return x.dataset === ds; });
    return s && s.cell_line ? s.cell_line : "";
  }

  // one n/N with its bar; the bar is geometry only, the text is the file's counts
  function shareEl(r, opts) {
    opts = opts || {};
    if (!r) return h("span", { class: "share nodata", title: "У цій групі немає придатних одиниць: 0/0" }, h("span", { class: "n" }, "0/0"));
    var what = r.unit === "compound" ? "сполук" : "лунок";
    var tip = r.passed + " з " + r.total + " " + what + (r.cutoff ? " проходять правило " + r.cutoff : " мають патерн") + ". ";
    if (r.ci_low !== null && r.ci_high !== null) tip += "Інтервал Клоппера–Пірсона 95 %: " + fmt(r.ci_low * 100, 0) + "–" + fmt(r.ci_high * 100, 0) + " %. ";
    tip += "Лунки одного планшета, дози і сполуки залежні: це не ймовірність класу.";
    return h("span", { class: "share" + (opts.mute ? " mute" : ""), title: tip },
      h("span", { class: "n" }, h("b", null, String(r.passed)), "/" + r.total),
      h("span", { class: "sbar", "aria-hidden": "true" }, h("i", { style: { width: (r.total ? (r.passed / r.total) * 100 : 0) + "%" } })));
  }
  function stanceBadge(stance, short) {
    return badge("stance-" + stance, (short ? STANCE_SHORT : STANCE_UK)[stance] || stance, STANCE_UK[stance]);
  }
  function tile(label, value, sub, tone) {
    return h("div", { class: "tile" + (tone ? " " + tone : "") }, h("div", { class: "l", text: label }), h("div", { class: "v" }, value), sub ? h("div", { class: "s" }, sub) : null);
  }
  function boSeg(label, key, options) {
    return seg(label, options, state.bo[key], function (v) { state.bo[key] = v; render(); });
  }
  function spacer(rem) { return h("div", { style: { height: rem || "var(--gap)" } }); }

  function statusStrip(b) {
    var a = b.assessment;
    var items = [b.integrity.state === "failed" ? badge("wrong", "верифікацію не пройдено") : stageBadge(b)];
    if (a) {
      items.push(h("span", null, "Гіпотеза: ", h("b", { text: a.leading_hypothesis ? "клас " + a.leading_hypothesis : "не визначена" })));
      items.push(h("span", null, "впевненість: ", h("b", { text: a.confidence ? CONF_UK[a.confidence] : "—" })));
      items.push(h("span", null, "альтернатива: ", h("b", { text: a.main_alternative ? "клас " + a.main_alternative : "—" })));
    } else if (b.integrity.state === "failed") items.push(h("span", null, h("b", { text: "верифікацію не пройдено: гіпотезу не показано" })));
    return h("div", { class: "strip", role: "status" }, items);
  }
  // ---- status panel (assessment.json) ----
  function statusPanel(b) {
    var a = b.assessment;
    var stage = b.integrity.state === "failed"
      ? badge("wrong", "верифікацію не пройдено · маніфест каже: " + (b.status === "complete" ? "повний" : "неповний"))
      : stageBadge(b);
    if (!a) {
      var failed = b.integrity.state === "failed";
      return card("Стан бонус-етапу", stage,
        failed
          ? h("div", { class: "callout bad", role: "alert" }, h("b", { text: "Верифікацію не пройдено: гіпотезу не показано. " }), h("span", { text: "Таблиці виводу не збігаються з маніфестом або між собою, тому жодного висновку (і жодного застарілого) тут немає. Причина: " }), h("span", { class: "mono", text: b.integrity.message }))
          : h("p", { class: "callout gray", text: "Цей запуск не містить bonus/assessment.json (старий формат v1): показано лише статус етапу і таблиці, які в ньому є." }),
        b.integrity.state === "legacy" ? how("Етап позначено «" + (b.status === "complete" ? "повний" : "неповний") + "»: " + (noteUk(b.reason) || "причини в маніфесті немає")) : null);
    }
    var refs = a.references || {};
    var done = function (ok) { return ok ? "ok" : "none"; };
    var refSub = refs.status === "absent" ? "немає придатних спостережень" : (refs.compounds + " сполук, " + refs.observations + " лунок · " + (refs.sources || []).join(", "));
    var lead = a.leading_hypothesis;
    var verified = a.expert_review && a.expert_review.status === "verified";
    var row1 = h("div", { class: "tiles5" },
      tile("Розрахунок профілів X", a.profile.status === "complete" ? "виконано" : "немає", "19 ознак × 3 EC", done(a.profile.status === "complete")),
      tile("Порівняння з референсами", a.comparison === "done" ? "виконано" : "немає", a.comparison === "absent" ? "немає обчислених знаків змін" : refs.status === "complete" ? "референси повні" : "референси неповні", done(a.comparison === "done" && refs.status === "complete")),
      tile("Спільний патерн (одна лунка)", a.joint_analysis === "complete" ? "виконано" : "не виконано", refSub, done(a.joint_analysis === "complete")),
      tile("Експертна оцінка", verified ? "перевірена" : a.expert_review.status === "withheld" ? "не підтверджена" : "немає", verified ? "прив'язана до цих таблиць" : "гіпотезу не показано", done(verified)),
      tile("Формально відхилено", String(a.formally_rejected) + " з " + a.of, "лічене протиріччя на точному вимірі EC80", a.formally_rejected === a.of ? "ok" : "warn"));
    var row2 = h("div", { class: "tiles5" },
      tile("Провідна гіпотеза", lead ? "Клас " + lead : "не визначена", lead ? CLASS_NAMES[lead] : "немає підтвердженої оцінки", lead ? "main" : "none"),
      tile("Впевненість", a.confidence ? CONF_UK[a.confidence] : "—", "частота збігу ≠ ймовірність класу", a.confidence === "low" ? "warn" : a.confidence ? "ok" : "none"),
      tile("Головна альтернатива", a.main_alternative ? "Клас " + a.main_alternative : "немає", a.main_alternative ? CLASS_NAMES[a.main_alternative] : "", a.main_alternative ? "main" : "none"),
      tile("Менш підтримуються", a.disfavoured.length ? a.disfavoured.join(", ") : "—", a.disfavoured.length ? "не відхилені формально" : "", "none"),
      tile("Стан етапу", b.status === "complete" ? "повний" : "неповний", b.status === "complete" ? "усі альтернативи відхилено формально" : "відхилено " + a.formally_rejected + " з " + a.of, b.status === "complete" ? "ok" : "warn"));
    var why = b.status === "complete" ? null : h("p", { class: "callout warn", style: { "margin-top": ".7rem" } },
      h("b", { text: "Чому етап неповний. " }),
      h("span", { text: "Не всі альтернативи відхилено формально: для цього потрібне лічене протиріччя на точному вимірі при EC80. " + (lead ? "Тому клас " + lead + " — провідна гіпотеза з впевненістю «" + CONF_UK[a.confidence] + "», а не доведений механізм." : "Тому інтерфейс не називає провідного класу.") }));
    return card("Стан бонус-етапу", stage, row1, spacer(".6rem"), row2, why);
  }

  // ---- summary tab ----
  function effect(ec, f) {
    return (D.bonus.x_effects || []).find(function (r) { return r.ec === ec && r.feature_id === f; }) || null;
  }
  function profileRow(ec, f) {
    return D.bonus.x_profiles.find(function (r) { return r.ec === ec && r.feature_id === f; }) || null;
  }
  function countRow(id) { return D.bonus.x_counts.find(function (r) { return r.condition_id === id; }) || null; }
  function compoundNames(cls) {
    var seen = {}, out = [];
    bj().comp.forEach(function (r) {
      if (r.class_id === cls && r.edge_rule === "applied" && r.cutoff === PRIMARY_CUT && r.pattern === PRIMARY && !seen[r.dataset + r.ref_compound]) {
        seen[r.dataset + r.ref_compound] = 1;
        out.push({ dataset: r.dataset, compound: r.ref_compound });
      }
    });
    return out;
  }
  function uniqueNames(list) {
    var seen = {}, out = [];
    list.forEach(function (x) { if (!seen[x.compound]) { seen[x.compound] = 1; out.push(x.compound); } });
    return out;
  }
  function sharesText(cls, pat, unit, cut) {
    return SRC.map(function (s) {
      var r = S("applied", cls, s, pat, unit, cut);
      return s + " " + (r ? r.passed + "/" + r.total : "0/0");
    }).join(", ");
  }
  function magnitudeLeader() {
    var rows = D.bonus.joint.magnitude.filter(function (r) { return r.scenario === "all" && r.scale === 10 && r.min_distance !== null; });
    if (!rows.length) return null;
    return rows.reduce(function (a, r) { return r.min_distance < a.min_distance ? r : a; });
  }
  function xFacts(b) {
    var items = [];
    var dm = b.well_map.filter(function (w) { return w.condition_id === "dmso"; }).length;
    var xs = b.well_map.filter(function (w) { return w.condition_id !== "dmso"; }).length;
    items.push(h("li", null, "X — окрема сполука на клітинах MDA-MB-231. Блок H14–L17: ", h("b", { text: String(xs) }), " лунок X (три повтори на кожен із EC20, EC50, EC80) і ", h("b", { text: String(dm) }), " лунок DMSO, 19 вимірів."));
    var e = ["x002", "x003", "x006"].map(function (f) { return effect("EC80", f); });
    if (e.every(Boolean)) {
      var side = function (r) { return r.n_above_max ? r.n_above_max + " з 3 повторів вище максимуму DMSO" : r.n_below_min ? r.n_below_min + " з 3 повторів нижче мінімуму DMSO" : "повтори в межах DMSO"; };
      items.push(h("li", null, "При EC80 найчіткіші зміни: площа ядра ", h("b", { text: fmt(e[0].median_pct, 1, true) + " %" }), " (" + side(e[0]) + "), середня інтенсивність ДНК ", h("b", { text: fmt(e[1].median_pct, 1) + " %" }), " (" + side(e[1]) + "), площа клітини ", h("b", { text: fmt(e[2].median_pct, 1, true) + " %" }), " (" + side(e[2]) + ")."));
    }
    return items;
  }
  function topRank(b) {
    var r = b.joint.ranking.filter(function (x) { return x.rank === 1; });
    return r.length === 1 ? r[0].class_id : null;
  }
  function summaryCard(b) {
    var a = b.assessment;
    var items = xFacts(b);
    var lead = a && a.leading_hypothesis;
    if (lead && b.joint) {
      var names = compoundNames(lead);
      items.push(h("li", null, h("b", { text: "Провідна гіпотеза — клас " + lead + " (" + CLASS_NAMES[lead] + "), впевненість " + CONF_UK[a.confidence] + ". " }),
        "Референсні лунки цього класу найчастіше показують потрійний патерн X: ядро більше, середня інтенсивність ДНК нижча, клітина більша — усе в одній лунці" + (topRank(b) === lead ? "; це найвищий збіг серед п'яти класів (числа — у картках і таблиці вище)." : " (числа — у картках і таблиці вище).")));
      items.push(h("li", { class: "caveat" }, h("b", { text: "Це частота збігу, а не ймовірність класу. " }),
        "Клас " + lead + " спирається на " + uniqueNames(names).length + " сполуки (" + uniqueNames(names).join(", ") + "); лунки і дози однієї сполуки залежні. Правило " + PRIMARY_CUT + " проходять: ", h("b", { text: sharesText(lead, PRIMARY, "compound", PRIMARY_CUT) }), " сполук."));
      var dd = discText(b);
      if (dd && (a.limitations || []).indexOf("signs_do_not_identify_classes") >= 0) {
        items.push(h("li", { class: "caveat" }, h("b", { text: "Знаки самі не розрізняють класи. " }), "Правильно класифіковано пар «сполука × джерело»: " + dd.correct + " з " + dd.of + (dd.base ? " (базова лінія " + dd.base + ")" : "") + ": збіг із класом " + lead + " не визначає механізм."));
      }
      if (a.main_alternative) {
        var alt = a.main_alternative;
        var mag = magnitudeLeader();
        items.push(h("li", null, "Головна альтернатива — клас " + alt + " (" + CLASS_NAMES[alt] + "): ", h("b", { text: sharesText(alt, PRIMARY, "well") }), " лунок, але правило " + PRIMARY_CUT + " проходять лише ", h("b", { text: sharesText(alt, PRIMARY, "compound", PRIMARY_CUT) }), " сполук. Що відрізняє " + lead + " від " + alt + " — на вкладці «Лідер проти альтернативи».",
          mag && mag.class_id !== lead && mag.class_id !== alt ? " За величиною зміни найближчий клас " + mag.class_id + " (" + mag.nearest_compound + ", " + mag.nearest_dataset + ")." : ""));
      }
    } else if (b.integrity.state === "failed") {
      items.push(h("li", { class: "caveat" }, h("b", { text: "Гіпотезу не показано: верифікацію не пройдено. " }), "Результати експертної оцінки і спільного аналізу не збігаються з поточними таблицями виводу, тому інтерфейс не називає жодного класу."));
    } else if (a && a.joint_analysis === "complete") {
      items.push(h("li", { class: "caveat" }, h("b", { text: "Гіпотезу не показано. " }), "Експертна оцінка не підтверджена цими таблицями, тому інтерфейс не називає жодного класу."));
    } else {
      items.push(h("li", { class: "caveat" }, h("b", { text: "Гіпотезу не визначено. " }), "Спільний аналіз однієї лунки не виконано (немає виписок референсів або joint-таблиць)."));
    }
    return card("Коротко", null, h("ul", { class: "facts" }, items));
  }
  function classGrid(b) {
    var j = b.joint, a = b.assessment;
    var stanceOf = {};
    j.decision.forEach(function (d) { stanceOf[d.class_id] = d; });
    var head = h("thead", null,
      h("tr", null, h("th", { rowspan: 2, text: "Клас" }), h("th", { rowspan: 2, text: "Позиція" }),
        h("th", { colspan: 2, class: "grp", title: "Основний патерн в одній лунці: площа ядра більша, середня інтенсивність ДНК нижча, площа клітини більша", text: "Лунки з основним патерном" }),
        h("th", { colspan: 2, class: "grp", title: "Правило " + PRIMARY_CUT + ": доза проходить, якщо ≥ 2/3 її лунок мають патерн; сполука — якщо ≥ 2/3 її доз проходять", text: "Сполуки, що проходять " + PRIMARY_CUT }),
        h("th", { rowspan: 2, title: "Основний патерн і ще нижча максимальна інтенсивність ДНК; обидва джерела разом, лунки залежні", text: "ще й максимум ДНК нижчий (обидва джерела)" })),
      h("tr", null, SRC.concat(SRC).map(function (s) { return h("th", { class: "sub", title: sourceCell(s) ? "клітини " + sourceCell(s) : "", text: s }); })));
    var rows = classIds().map(function (c) {
      var d = stanceOf[c];
      return h("tr", { class: c === (a && a.leading_hypothesis) ? "is-lead" : null },
        h("td", null, h("div", { class: "clsname" }, h("span", { class: "cls", text: c }), h("span", { class: "small", text: CLASS_NAMES[c] }))),
        h("td", null, d ? stanceBadge(d.stance, true) : h("span", { class: "muted small", text: "—" })),
        SRC.map(function (s) { return h("td", null, shareEl(S("applied", c, s, PRIMARY, "well"))); }),
        SRC.map(function (s) { return h("td", null, shareEl(S("applied", c, s, PRIMARY, "compound", PRIMARY_CUT))); }),
        h("td", null, shareEl(S("applied", c, "ALL", "with_max", "well"), { mute: true })));
    });
    return card("П'ять класів: скільки референсних лунок показують патерн X", h("span", { class: "muted small", text: "джерела окремо · правило краю застосовано" }),
      h("div", { class: "table-wrap" }, h("table", { class: "matrix" }, head, h("tbody", null, rows))),
      how("Кожна частка — «пройшло / усього». Смужка — лише геометрія. Лунки одного планшета, дози й сполуки залежні, тому частка не є ймовірністю класу."),
      srcLine("bonus/joint_summary.csv", "позиції: bonus/joint_decision.csv"));
  }
  function regimeCallout(b) {
    var a = b.assessment, reg = a && a.count_regime;
    if (!reg || !a.leading_hypothesis) return null;
    var lead = a.leading_hypothesis;
    var per = (reg.references_retained_pct || {})[lead] || {};
    var parts = SRC.filter(function (s) { return per[s]; }).map(function (s) { return fmt(per[s][0], 1) + "–" + fmt(per[s][1], 1) + " % (" + s + ")"; });
    if (!parts.length) return null;
    return h("div", { class: "callout warn", role: "note" }, h("b", { text: "Головне обмеження: режим числа клітин. " }),
      h("span", { text: "Референси класу " + lead + " зберігають лише " + parts.join(" і ") + " клітин проти " + pctTxt(reg.x_nuclei_pct_dmso_ec80) + " ядер у X при EC80. Це зовсім інший режим: збіг напрямків не доводить спільного механізму." }));
  }
  function renderSummary(root, b) {
    if (b.joint) {
      root.appendChild(classGrid(b));
      root.appendChild(spacer());
      var reg = regimeCallout(b);
      if (reg) { root.appendChild(reg); root.appendChild(spacer()); }
    } else if (b.decision && b.decision.length) {
      root.appendChild(legacyVerdicts(b));
      root.appendChild(spacer());
    }
    root.appendChild(summaryCard(b));
    if (b.extended_v4) {
      root.appendChild(spacer());
      root.appendChild(v4TwoTierCard(b));
    }
  }
  // four numbers of the summary: every one is a row of joint_summary.csv or a field of assessment.json
  function plUk(n, one, few, many) {
    var a = Math.abs(n) % 100, d = a % 10;
    return a > 10 && a < 20 ? many : d === 1 ? one : d >= 2 && d <= 4 ? few : many;
  }
  function bonusHero(b) {
    var a = b.assessment, lead = a && a.leading_hypothesis;
    if (!lead || !b.joint) return null;
    var cards = SRC.map(function (src) {
      var r = S("applied", lead, src, PRIMARY, "well");
      var nc = r && r.n_compounds !== null && r.n_compounds !== undefined ? " · " + r.n_compounds + " " + plUk(r.n_compounds, "сполука", "сполуки", "сполук") : "";
      return kpi(src + " · лунки класу " + lead + " з основним патерном", r ? r.passed + "/" + r.total : "0/0", "частка лунок не є ймовірністю класу" + nc);
    });
    cards.push(kpi("альтернатив відхилено формально", a.formally_rejected + " з " + a.of, "впевненість: " + (a.confidence ? CONF_UK[a.confidence] : "—")));
    return hero(cards, "n" + cards.length, SRC.length);
  }
  // the reason of the formal table is written in English; the joint table holds the same position in Ukrainian
  function expertReason(b, cls, fallback) {
    var jd = b.joint && b.joint.decision.find(function (d) { return d.class_id === cls; });
    return jd ? plain(jd.reason) : /[а-яіїєґ]/i.test(fallback || "") ? plain(fallback) : "Пояснення до цього класу є лише в таблиці формального розбору (bonus/decision.csv).";
  }
  function legacyVerdicts(b) {
    return card("П'ять класів механізму", h("span", { class: "muted small", text: "формальний розбір лічених доказів" }),
      h("div", { class: "verdicts" }, b.decision.map(function (d) {
        var vl = { selected: "провідна (попередньо)", rejected: "відхилено", unresolved: "не вирішено" }[d.verdict] || d.verdict;
        return h("div", { class: "verdict" + (d.verdict === "selected" ? " selected" : "") },
          h("div", { class: "row" }, h("span", { class: "cls", text: d.class_id }), h("span", { class: "spacer" }), h("span", { class: "badge b-" + d.verdict, text: vl })),
          h("p", { class: "small", style: { "font-weight": 600, margin: ".2rem 0" }, text: CLASS_NAMES[d.class_id] || "" }),
          h("p", { class: "small", text: expertReason(b, d.class_id, d.reason) }),
          h("p", { class: "muted small", text: "впевненість: " + (CONF_UK[d.confidence] || d.confidence || "—") }),
          h("p", { class: "src", text: d.evidence_keys }));
      })), srcLine("bonus/decision.csv"));
  }

  // ---- experiment tab ----
  function wellMap(b) {
    var rows = ["H", "I", "J", "K", "L"], cols = [14, 15, 16, 17];
    var cs = 62, ml = 34, mt = 30;
    var W = ml + cols.length * cs + 6, H = mt + rows.length * cs + 6;
    var svg = s("svg", { class: "bo-map", viewBox: "0 0 " + W + " " + H, role: "group", "aria-label": "Блок H14–L17: 20 лунок, X у лунках I–K колонок 15–17, DMSO по краях" });
    cols.forEach(function (c, j) { svg.appendChild(s("text", { x: ml + (j + 0.5) * cs, y: 18, "text-anchor": "middle" }, String(c))); });
    rows.forEach(function (r, i) { svg.appendChild(s("text", { x: 14, y: mt + (i + 0.5) * cs + 4, "text-anchor": "middle" }, r)); });
    var sel = state.bo.well;
    b.well_map.forEach(function (w) {
      var i = rows.indexOf(w.row), j = cols.indexOf(w.col);
      var cx = ml + (j + 0.5) * cs, cy = mt + (i + 0.5) * cs;
      var isX = w.condition_id !== "dmso";
      var dark = isX && w.ec === "EC80"; // white text only on the darkest step (>= 4.5:1)
      var g = s("g", {
        class: "well-g" + (sel === w.well ? " selected" : ""), role: "button", tabindex: "0", "aria-pressed": sel === w.well ? "true" : "false",
        "aria-label": w.well + ", " + (isX ? "X " + w.ec + ", повтор " + w.replicate : "DMSO, контроль " + w.replicate) + ", ядер " + (fmt(w.count, 0) || "немає"),
        onclick: function () { state.bo.well = w.well; render(); focusSel('.bo-map [data-well="' + w.well + '"]'); },
        onkeydown: function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); state.bo.well = w.well; render(); focusSel('.bo-map [data-well="' + w.well + '"]'); } }
      },
        s("circle", { class: "well " + (isX ? "w-x" + w.ec.slice(2) : "w-dmso"), cx: cx, cy: cy, r: 23 }),
        s("circle", { class: "well-ring", cx: cx, cy: cy, r: 26.5 }),
        s("text", { class: "wl" + (dark ? " on-dark" : ""), x: cx, y: cy - 2, "text-anchor": "middle" }, w.well),
        s("text", { class: "ws" + (dark ? " on-dark" : ""), x: cx, y: cy + 12, "text-anchor": "middle" }, isX ? w.ec : "DMSO"),
        s("title", null, w.well + " · " + (isX ? "X " + w.ec + " · повтор " + w.replicate : "DMSO · контроль " + w.replicate) + " · ядер: " + (fmt(w.count, 0) || "немає")));
      g.dataset.well = w.well;
      svg.appendChild(g);
    });
    var picked = b.well_map.find(function (w) { return w.well === sel; });
    var detail = picked
      ? h("p", { class: "small", style: { "margin-top": ".4rem" } }, h("b", { text: picked.well }), picked.condition_id === "dmso" ? " · DMSO, контроль " + picked.replicate + " з 11" : " · X " + picked.ec + ", повтор " + picked.replicate + " з 3", " · ядер у лунці: ", val(picked.count, 0))
      : how("Оберіть лунку, щоб побачити число ядер. Кожен рівень EC займає окрему колонку: вплив дози не відокремити від положення на планшеті.");
    return card("Блок H14–L17", h("div", { class: "row" }, svgExportBtn("x_map", function () { return document.querySelector(".bo-map"); })), svg,
      h("div", { class: "legend" }, h("span", null, h("span", { class: "swatch ring" }), "DMSO (11 контролів)"),
        h("span", null, h("span", { class: "swatch e20" }), "X EC20"), h("span", null, h("span", { class: "swatch e50" }), "X EC50"), h("span", null, h("span", { class: "swatch e90" }), "X EC80"),
        h("span", null, h("span", { class: "swatch sel" }), "обрана лунка")), detail, srcLine("contracts/bonus_map.csv", "ядра: bonus/wells.csv"));
  }
  function countsCard(b) {
    var rows = b.x_counts.slice().sort(function (p, q) { var o = ["dmso", "x_ec20", "x_ec50", "x_ec80"]; return o.indexOf(p.condition_id) - o.indexOf(q.condition_id); });
    var comments = {};
    rows.forEach(function (r) { if (r.comment) comments[r.comment] = 1; });
    var bars = rows.map(function (r) {
      var v = r.nuclei_pct_dmso;
      return h("div", { class: "cbar" + (r.condition_id === "dmso" ? " ctrl" : "") }, h("span", { text: r.condition_id === "dmso" ? "DMSO" : "X " + r.condition_id.split("_")[1].toUpperCase() }),
        h("span", { class: "track", title: "Ядра: " + pctTxt(v) + " від середнього DMSO" }, h("i", { style: { width: Math.max(0, Math.min(100, v === null ? 0 : v)) + "%" } })),
        h("span", { class: "num" }, pctTxt(v)));
    });
    var t = h("table", null, h("thead", null, h("tr", null, ["Група", "n", "Ядра, середнє", "Ядра, % DMSO", "Клітини, % DMSO"].map(function (x, i) { return h("th", { class: i ? "num" : null, text: x }); }))),
      h("tbody", null, rows.map(function (r) {
        return h("tr", null, h("td", { text: r.condition_id === "dmso" ? "DMSO" : "X " + r.condition_id.split("_")[1].toUpperCase() }), h("td", { class: "num", text: String(r.n_wells) }),
          h("td", { class: "num" }, val(r.nuclei_mean, 0)), h("td", { class: "num" }, pct(r.nuclei_pct_dmso)), h("td", { class: "num" }, pct(r.cells_pct_dmso)));
      })));
    return card("Зміна числа клітин", null, h("div", { class: "cbars" }, bars), spacer(".5rem"), h("div", { class: "table-wrap" }, t),
      Object.keys(comments).map(function (c) { return how("Примітка до таблиці: " + noteUk(c) + ". Падіння числа клітин не доводить токсичність."); }));
  }
  function bfeat(f) {
    var x = D.bonus.features.find(function (z) { return z.feature_id === f; });
    return x ? x.source_label : f;
  }
  function directionsCard(b) {
    var ec = state.bo.dirEc;
    var eff = b.x_effects;
    if (!eff) return card("Ключові морфологічні зміни", null, empty("Немає bonus/x_effects.csv", "Порівняння з діапазоном DMSO з'явиться в запусках нового формату."));
    var rows = KEY_FEATURES.map(function (f) { return { f: f, e: effect(ec, f), p: profileRow(ec, f) }; }).filter(function (r) { return r.e; });
    var m = Math.max.apply(null, rows.map(function (r) { return Math.max(Math.abs(r.e.min_pct), Math.abs(r.e.max_pct)); }).concat([1e-9]));
    var body = rows.map(function (r) {
      var e = r.e;
      var lo = Math.min(e.min_pct, e.max_pct), hi = Math.max(e.min_pct, e.max_pct);
      var left = 50 + (lo / m) * 50, wd = ((hi - lo) / m) * 50;
      var med = 50 + (e.median_pct / m) * 50;
      var bar = h("div", { class: "dirbar", title: "Медіана " + fmt(e.median_pct, 1) + " %, діапазон трьох повторів " + fmt(e.min_pct, 1) + " … " + fmt(e.max_pct, 1) + " %" },
        h("i", { class: "range", style: { left: left + "%", width: Math.max(wd, 0.6) + "%" } }), h("i", { class: "med", style: { left: med + "%" } }));
      var out = e.n_above_max ? e.n_above_max + " з 3 вище максимуму DMSO" : e.n_below_min ? e.n_below_min + " з 3 нижче мінімуму DMSO" : "у межах DMSO";
      return h("tr", null,
        h("td", null, featCell(bfeatUk(r.f), bfeat(r.f))),
        h("td", null, r.p ? h("span", { class: "dir dir-" + r.p.direction, text: DIR_UK[r.p.direction] || r.p.direction }) : h("span", { class: "muted", text: "—" })),
        h("td", { class: "num" }, h("b", null, fmt(e.median_pct, 1, true) + " %")),
        h("td", null, bar),
        h("td", { class: "small", text: out }),
        h("td", { class: "num" }, val(e.z, 1)));
    });
    var t = h("table", null, h("thead", null, h("tr", null, ["Вимір", "Напрям", "Зміна, %", "Діапазон трьох повторів", "Проти діапазону DMSO", "z"].map(function (x, i) { return h("th", { class: i === 2 || i === 5 ? "num" : null, text: x }); }))), h("tbody", null, body));
    return card("Ключові морфологічні зміни", h("div", { class: "row" }, boSeg("EC", "dirEc", ["EC20", "EC50", "EC80"].map(function (e) { return { value: e, label: e }; }))),
      h("div", { class: "table-wrap" }, t),
      how("Зміна — медіана трьох повторів проти медіани 11 DMSO, у відсотках. Смужка: діапазон повторів, мітка — медіана, центр — нуль. «Поза діапазоном DMSO» — скільки повторів лежить за мінімумом-максимумом 11 контролів. Це опис 20 лунок, не статистичний тест."));
  }

  function xHeatCard(b) {
    var scale = b.x_effects ? state.bo.scale : "z";
    var ecs = ["EC20", "EC50", "EC80"];
    var by = {};
    b.x_profiles.forEach(function (r) { by[r.ec + "|" + r.feature_id] = r; });
    var eff = {};
    (b.x_effects || []).forEach(function (r) { eff[r.ec + "|" + r.feature_id] = r; });
    function value(e, f) { return scale === "pct" ? (eff[e + "|" + f] || {}).median_pct : by[e + "|" + f].median_z; }
    var all = [];
    ecs.forEach(function (e) { b.features.forEach(function (f) { var v = value(e, f.feature_id); if (v !== null && v !== undefined) all.push(Math.abs(v)); }); });
    var m = Math.max.apply(null, all.concat([1e-9]));
    var rowH = 40, lw = 400, cw = 86, top = 28;
    var W = lw + cw * 3 + 10, H = top + b.features.length * rowH + 6;
    var svg = s("svg", { class: "heat x-heat", viewBox: "0 0 " + W + " " + H, role: "group", "aria-label": "19 ознак X на трьох рівнях EC" });
    svg.appendChild(hatchDefs());
    ecs.forEach(function (e, j) { svg.appendChild(s("text", { class: "hh", x: lw + j * cw + cw / 2, y: 18, "text-anchor": "middle" }, "X " + e)); });
    b.features.forEach(function (f, i) {
      var y = top + i * rowH;
      svgFeat(svg, lw - 8, y + 16, bfeatUk(f.feature_id), f.source_label, 48);
      ecs.forEach(function (e, j) {
        var key = e + "|" + f.feature_id;
        var r = by[key];
        var v = value(e, f.feature_id);
        var sel = state.bo.cell === key;
        var g = s("g", {
          class: "hcell-g", tabindex: "0", role: "button", "aria-pressed": sel ? "true" : "false",
          "aria-label": bfeatUk(f.feature_id) + ", " + e + ": " + (scale === "pct" ? "зміна " : "z ") + (fmt(v, scale === "pct" ? 1 : 2) || "немає"),
          onclick: function () { state.bo.cell = key; render(); focusSel('.hcell-g[data-key="' + key + '"]'); },
          onkeydown: function (ev) { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); state.bo.cell = key; render(); focusSel('.hcell-g[data-key="' + key + '"]'); } }
        }, s("rect", { class: "hcell", x: lw + j * cw + 2, y: y + 2, width: cw - 4, height: rowH - 4, rx: 4, fill: zColor(v === undefined ? null : v, m), style: sel ? { stroke: INK, "stroke-width": 2.5 } : null }),
          s("text", { x: lw + j * cw + cw / 2, y: y + 16, "text-anchor": "middle", style: { fill: INK, "font-weight": 600 } }, v === null || v === undefined ? "немає" : fmt(v, scale === "pct" ? 0 : 1)),
          s("title", null, bfeatUk(f.feature_id) + " · " + e + ": z = " + (fmt(r.median_z) || "немає") + ", Δ = " + (fmt(r.delta) || "немає") + (eff[key] ? ", зміна " + fmt(eff[key].median_pct, 1) + " %" : "") + (r.reason ? " · " + noteUk(r.reason) : "")));
        g.dataset.key = key;
        svg.appendChild(g);
      });
    });
    var scaleSeg = b.x_effects ? boSeg("Показник", "scale", [{ value: "z", label: "z проти DMSO", title: "медіанний z проти DMSO" }, { value: "pct", label: "% зміни", title: "медіана змін у відсотках проти медіани DMSO" }]) : null;
    return card("19 ознак × 3 EC", h("div", { class: "row" }, signLegend(),
      svgExportBtn("x_profiles", function () { return document.querySelector(".x-heat"); }), exportBtn("x_profiles", function () {
        var out = [["ec", "feature_id", "median_z", "delta", "n_same", "reason"]];
        b.x_profiles.forEach(function (r) { out.push([r.ec, r.feature_id, r.median_z, r.delta, r.n_same, r.reason]); });
        return out;
      })), scaleSeg, svg, srcLine(scale === "pct" ? "bonus/x_effects.csv" : "bonus/x_profiles.csv"));
  }
  function xDetail(b) {
    if (!state.bo.cell) return h("p", { class: "muted", text: "Оберіть клітинку, щоб побачити три повтори, центр контролю, Δ і положення проти діапазону DMSO. Штрихування: значення немає (наприклад, нульова SD контролю); це не нуль." });
    var parts = state.bo.cell.split("|");
    var r = b.x_profiles.find(function (x) { return x.ec === parts[0] && x.feature_id === parts[1]; });
    var f = b.features.find(function (x) { return x.feature_id === parts[1]; });
    var e = effect(parts[0], parts[1]);
    return h("dl", { class: "dl" },
      h("dt", { text: "Ознака" }), h("dd", null, featCell(bfeatUk(f.feature_id), f.source_label)),
      h("dt", { text: "Повтори I · J · K" }), h("dd", null, r.raw.map(function (v, i) { return [i ? " · " : "", val(v, 1)]; })),
      h("dt", { text: "Контроль: сер. ± SD" }), h("dd", null, val(r.ctrl_mean, 1), " ± ", val(r.ctrl_sd, 1)),
      h("dt", { text: "Медіана · Δ" }), h("dd", null, val(r.median_raw, 1), " · ", val(r.delta, 1)),
      h("dt", { text: "Медіанний z" }), h("dd", null, val(r.median_z, 2)),
      h("dt", { text: "Напрям · узгоджено" }), h("dd", { text: (DIR_UK[r.direction] || r.direction) + " · " + (r.n_same === null ? "немає" : r.n_same + " з 3") }),
      e ? [h("dt", { text: "Зміна, % (діапазон)" }), h("dd", null, val(e.median_pct, 1, " %"), " (", val(e.min_pct, 1), " … ", val(e.max_pct, 1), ")"),
        h("dt", { text: "Проти діапазону DMSO" }), h("dd", { text: e.n_above_max + " з 3 вище максимуму · " + e.n_below_min + " з 3 нижче мінімуму" }),
        h("dt", { text: "Сусідні контролі" }), h("dd", null, "той самий стовпець: ", val(e.same_column_pct, 1, " %"), " · парний ряд: ", val(e.paired_row_pct, 1, " %")),
        h("dt", { text: "Без одного контролю" }), h("dd", null, val(e.loo_min_pct, 1, " %"), " … ", val(e.loo_max_pct, 1, " %"))] : null,
      r.reason ? h("dt", { text: "Причина" }) : null, r.reason ? h("dd", { text: noteUk(r.reason) }) : null);
  }
  function renderExperiment(root, b) {
    var top = h("div", { class: "grid cols-map" }, wellMap(b), countsCard(b));
    root.appendChild(top);
    root.appendChild(spacer());
    root.appendChild(directionsCard(b));
    if (b.extended_v4) {
      root.appendChild(spacer());
      root.appendChild(v4OrganellesCard(b));
    }
    root.appendChild(spacer());
    var side = h("div", { class: "stack" }, card("Обрана клітинка", h("span", { class: "muted small", text: state.bo.cell ? state.bo.cell.split("|").reverse().join(" · ") : "ще не обрано" }), xDetail(b)));
    if (b.figure) side.appendChild(h("details", { class: "fig card" }, h("summary", { text: "Статичний рисунок профілю X" }), h("img", { class: "figure-img", src: "data:image/png;base64," + b.figure, alt: "Профіль X" }), srcLine("bonus/figures/x.png")));
    var grid = h("div", { class: "grid cols-2" }, xHeatCard(b), side);
    root.appendChild(grid);
  }

  // ---- joint pattern tab ----
  function matrixCard(b) {
    var st = state.bo, bjd = bj();
    var unit = st.unit, cut = unit === "compound" ? st.cutoff : "";
    var showAll = unit === "well" && st.sigma === "on";
    var classes = classIds();
    var head1 = h("tr", null, h("th", { rowspan: 2, text: "Варіант патерну" }), classes.map(function (c) {
      return h("th", { colspan: showAll ? 3 : 2, class: "grp" + (c === (b.assessment && b.assessment.leading_hypothesis) ? " is-lead" : ""), title: CLASS_NAMES[c], text: "Клас " + c });
    }));
    var head2 = h("tr", null, classes.map(function () { return (showAll ? SRC.concat(["ALL"]) : SRC).map(function (s) { return h("th", { class: "sub", title: s === "ALL" ? "обидва джерела разом (лунки залежні)" : (sourceCell(s) ? "клітини " + sourceCell(s) : ""), text: s === "ALL" ? "Σ" : s }); }); }));
    var groupOf = function (p) { return CORE_PATTERNS.indexOf(p) >= 0 ? 0 : /^pair_sd/.test(p) ? 1 : 2; };
    var labels = ["Основні варіанти", "Пара «ядро більше, ДНК блідіша» за порогом SD", "Описові лічильники (не патерн X)"];
    var body = [];
    var last = -1;
    bjd.patterns.forEach(function (p) {
      var g = groupOf(p);
      if (g !== last) { body.push(h("tr", { class: "grouprow" }, h("td", { colspan: 1 + classes.length * (showAll ? 3 : 2), text: labels[g] }))); last = g; }
      var info = patternInfo(p);
      body.push(h("tr", { class: p === PRIMARY ? "primary" : null },
        h("td", null, h("div", { class: "pname" }, info[0], p === PRIMARY ? h("span", { class: "badge b-neutral", text: "основний" }) : null), h("div", { class: "muted small", text: info[1] })),
        classes.map(function (c) {
          return (showAll ? SRC.concat(["ALL"]) : SRC).map(function (s) {
            return h("td", { class: c === (b.assessment && b.assessment.leading_hypothesis) ? "is-lead" : null }, shareEl(S(st.edge, c, s, p, unit, cut), { mute: s === "ALL" }));
          });
        })));
    });
    var controls = h("div", { class: "toolbar inner" },
      boSeg("Правило краю", "edge", [{ value: "applied", label: "застосовано", title: "виключає лунки без контролю на краю планшета" }, { value: "not_applied", label: "не застосовано" }]),
      boSeg("Одиниця", "unit", [{ value: "well", label: "лунки" }, { value: "compound", label: "сполуки" }]),
      unit === "compound" ? boSeg("Поріг правила", "cutoff", CUTS.map(function (c) { return { value: c, label: c }; })) : boSeg("Колонка Σ (обидва джерела разом)", "sigma", [{ value: "off", label: "сховати" }, { value: "on", label: "показати" }]));
    var note = unit === "well"
      ? "Лунка рахується, якщо в ній одночасно виконано всі умови варіанта. Кількість лунок різна для різних класів і джерел, тому дивіться на n/N, а не лише на смужку."
      : "Сполука проходить, якщо не менше " + cut + " її доз пройшли, а доза проходить, якщо не менше " + cut + " її лунок мають патерн. Одиниця тут — сполука, тож знаменник дуже малий.";
    return card("Варіанти патерну за класами і джерелами", baseSliceTag(), controls,
      h("div", { class: "table-wrap" }, h("table", { class: "matrix wide" }, h("thead", null, head1, head2), h("tbody", null, body))),
      how(note));
  }
  function subgroupCard(b) {
    var st = state.bo, pats = bj().patterns.filter(function (p) { return CORE_PATTERNS.indexOf(p) >= 0; });
    var pat = pats.indexOf(st.subPat) >= 0 ? st.subPat : PRIMARY;
    var keys = {};
    var rows = [];
    bj().sum.forEach(function (r) {
      if (r.scope === "subgroup" && r.edge_rule === st.edge && r.pattern === pat && r.unit === "well" && r.dataset !== "ALL") {
        var k = r.class_id + "|" + r.subgroup;
        if (!keys[k]) { keys[k] = 1; rows.push({ c: r.class_id, sub: r.subgroup }); }
      }
    });
    rows.sort(function (a, c) { return a.c < c.c ? -1 : a.c > c.c ? 1 : a.sub < c.sub ? -1 : 1; });
    var t = h("table", { class: "matrix" }, h("thead", null, h("tr", null, h("th", { text: "Клас · підгрупа" }), SRC.map(function (s) { return h("th", { text: s + " · лунки" }); }), SRC.map(function (s) { return h("th", { text: s + " · сполуки " + PRIMARY_CUT }); }))),
      h("tbody", null, rows.map(function (r) {
        return h("tr", null, h("td", null, h("b", { text: r.c }), " · " + subgroupUk(r.sub)),
          SRC.map(function (s) { return h("td", null, shareEl(SG(st.edge, r.c, r.sub, s, pat, "well"))); }),
          SRC.map(function (s) { return h("td", null, shareEl(SG(st.edge, r.c, r.sub, s, pat, "compound", PRIMARY_CUT))); }));
      })));
    return card("Підгрупи всередині класів", h("div", { class: "row" }, baseSliceTag(), boSeg("Варіант", "subPat", pats.map(function (p) { return { value: p, label: patternInfo(p)[0] }; }))),
      h("div", { class: "table-wrap" }, t),
      how("Підгрупи показують, чи клас однорідний. Якщо підгрупи розходяться (наприклад, Aurora і PLK), клас не має одного очікуваного напрямку."));
  }
  function renderJoint(root, b) {
    root.appendChild(h("p", { class: "callout", text: "Питання: чи показує одна оброблена лунка референсу (проти DMSO свого планшета) одразу всі зміни X? Основний патерн — площа ядра ↑, середня інтенсивність ДНК ↓, площа клітини ↑. Значення різних лунок, сполук і доз ніколи не змішуються в один патерн." }));
    root.appendChild(spacer(".8rem"));
    root.appendChild(matrixCard(b));
    root.appendChild(spacer());
    root.appendChild(subgroupCard(b));
    if (b.extended_v4) {
      root.appendChild(spacer());
      root.appendChild(v4ExtendedSlicesCard(b));
    }
  }

  // ---- compounds and doses tab ----
  function cutoffMatrix(b) {
    var st = state.bo, pat = st.cpat;
    var head = h("thead", null, h("tr", null, h("th", { rowspan: 2, text: "Клас" }), SRC.map(function (s) { return h("th", { colspan: 3, class: "grp", title: sourceCell(s) ? "клітини " + sourceCell(s) : "", text: s }); })),
      h("tr", null, SRC.map(function () { return CUTS.map(function (c) { return h("th", { class: "sub" + (c === st.cutoff ? " cur" : ""), text: c }); }); })));
    var body = classIds().map(function (c) {
      return h("tr", { class: c === (b.assessment && b.assessment.leading_hypothesis) ? "is-lead" : null }, h("td", null, h("b", { text: c })),
        SRC.map(function (s) { return CUTS.map(function (cu) { return h("td", { class: cu === st.cutoff ? "cur" : null }, shareEl(S(st.edge, c, s, pat, "compound", cu))); }); }));
    });
    return h("div", { class: "table-wrap" }, h("table", { class: "matrix" }, head, h("tbody", null, body)));
  }
  function renderCompounds(root, b) {
    var st = state.bo;
    var pats = bj().patterns.filter(function (p) { return CORE_PATTERNS.indexOf(p) >= 0; });
    if (pats.indexOf(st.cpat) < 0) st.cpat = PRIMARY;
    var clsOpts = [{ value: "all", label: "Усі" }].concat(classIds().map(function (c) { return { value: c, label: c }; }));
    root.appendChild(h("div", { class: "toolbar" },
      boSeg("Варіант патерну", "cpat", pats.map(function (p) { return { value: p, label: patternInfo(p)[0] }; })),
      boSeg("Правило краю", "edge", [{ value: "applied", label: "застосовано" }, { value: "not_applied", label: "не застосовано" }]),
      boSeg("Поріг", "cutoff", CUTS.map(function (c) { return { value: c, label: c }; })),
      boSeg("Клас", "ccls", clsOpts)));
    root.appendChild(card("Скільки сполук проходить правило доз при порогах 1/2, 2/3, 3/4", h("span", { class: "muted small", text: patternInfo(st.cpat)[0] + " · джерела окремо" }), cutoffMatrix(b),
      how("Доза проходить, якщо не менше порогу її лунок мають патерн; сполука проходить, якщо не менше порогу її доз пройшли. Кожна доза й сполука має рівну вагу, щоб одна сполука з багатьма лунками не переважила інші.")));
    root.appendChild(spacer());
    var rows = bj().comp.filter(function (r) { return r.edge_rule === st.edge && r.cutoff === st.cutoff && r.pattern === st.cpat && (st.ccls === "all" || r.class_id === st.ccls); });
    rows.sort(function (p, q) { return p.class_id < q.class_id ? -1 : p.class_id > q.class_id ? 1 : p.dataset < q.dataset ? 1 : p.dataset > q.dataset ? -1 : p.ref_compound < q.ref_compound ? -1 : 1; });
    var lead = b.assessment && b.assessment.leading_hypothesis;
    var t = h("table", { class: "comp" }, h("thead", null, h("tr", null, [["Клас", ""], ["Підгрупа", ""], ["Сполука", ""], ["Джерело", ""], ["Лунки з патерном", "num"], ["Дози, що пройшли", "num"], ["Планшети", "num"], ["Проходить " + st.cutoff, ""]].map(function (x) { return h("th", { class: x[1] || null, text: x[0] }); }))),
      h("tbody", null, rows.map(function (r) {
        return h("tr", { class: r.class_id === lead ? "is-lead" : null },
          h("td", null, h("b", { text: r.class_id })), h("td", { text: subgroupUk(r.subgroup) }), h("td", { class: "mono", text: r.ref_compound }), h("td", { text: r.dataset }),
          h("td", { class: "num", title: "лунок із патерном з усіх придатних" }, h("b", null, String(r.n_obs_passed)), "/" + r.n_obs),
          h("td", { class: "num", title: "доз, що пройшли, з усіх придатних доз" }, h("b", null, String(r.n_doses_passed)), "/" + r.n_doses),
          h("td", { class: "num", text: String(r.n_plates) }),
          h("td", null, h("span", { class: "badge " + (r.passed ? "b-correct" : "b-neutral"), text: r.passed ? "так" : "ні" })));
      })));
    var excluded = ((b.assessment && b.assessment.references) || {}).edge_excluded_compounds || [];
    root.appendChild(card("Унікальні сполуки і дози (" + rows.length + " рядків)", null, rows.length ? h("div", { class: "table-wrap tall" }, t) : empty("Немає рядків", "Для цього поєднання варіанта, класу й правила краю сполук немає."),
      how("Лунки однієї сполуки й дози залежні: це одна біологічна одиниця, а не незалежні повтори." + (excluded.length && st.edge === "applied" ? " Правило краю виключає сполуки без контролю на краю планшета: " + excluded.join(", ") + "." : ""))));
  }

  // ---- arguments tab ----
  function evidenceFor(cls) { return (D.bonus.evidence || []).filter(function (r) { return r.class_id === cls; }); }
  function keyLine(key) {
    var base = key.split("@"), parts = base[0].split(":");
    var r = bj().idx[sumKey("applied", "class", parts[0], "", parts[1], parts[2], parts[3], base[1] || "")];
    var info = patternInfo(parts[2]);
    return h("li", null, h("span", { class: "keysrc", text: parts[1] === "ALL" ? "Разом" : parts[1] }), " · " + info[0] + " · " + (parts[3] === "compound" ? "сполуки " + (base[1] || "") : "лунки") + ": ", shareEl(r));
  }
  function renderArgs(root, b) {
    var st = state.bo;
    var a = b.assessment;
    var ids = classIds();
    if (ids.indexOf(st.acls) < 0) st.acls = (a && a.leading_hypothesis) || ids[0];
    var c = st.acls;
    root.appendChild(h("div", { class: "toolbar" }, boSeg("Клас", "acls", ids.map(function (x) { return { value: x, label: x + " · " + CLASS_NAMES[x].split(",")[0] }; }))));
    var jd = b.joint && b.joint.decision.find(function (d) { return d.class_id === c; });
    var dec = (b.decision || []).find(function (d) { return d.class_id === c; });
    var grid = h("div", { class: "grid cols-2e" });
    var left = h("div", { class: "stack" });
    if (jd) {
      left.appendChild(card("Спільний патерн · позиція експерта", stanceBadge(jd.stance),
        h("p", { class: "muted small" }, "Висновок: " + clsTitle(c) + " · впевненість ", h("b", { text: CONF_UK[jd.confidence] })),
        h("p", { class: "reason", text: plain(jd.reason) }),
        h("p", { class: "muted small", style: { "margin-top": ".3rem" }, text: "Кожен дріб нижче — рядок підсумкової таблиці спільного патерну." }),
        h("h3", { style: { margin: ".7rem 0 .3rem" }, text: "Цитовані частки" }),
        jd.joint_keys.length ? h("ul", { class: "keylist" }, jd.joint_keys.map(keyLine)) : h("p", { class: "muted small", text: "Клас не цитує жодного рядка: позиція «не вирішено» без чисел." }),
        srcLine("references/joint_review.csv", "частки: bonus/joint_summary.csv")));
    } else if (b.integrity.state !== "failed") {
      left.appendChild(card("Спільний патерн · позиція експерта", null, empty("Позиції експерта немає", "Для цього запуску немає joint_decision.csv, тому інтерфейс не оцінює клас за спільним патерном.")));
    }
    var right = h("div", { class: "stack" });
    if (dec) {
      var vl = { selected: "провідна (попередньо)", rejected: "відхилено формально", unresolved: "не відхилено, не вирішено" }[dec.verdict] || dec.verdict;
      right.appendChild(card("Формальний розбір", h("span", { class: "badge b-" + dec.verdict, text: vl }),
        h("p", { class: "reason", text: jd ? "Формальний розбір рахує лише лічені протиріччя на EC80; пояснення позиції — у картці ліворуч." : expertReason(b, c, dec.reason) }),
        h("p", { class: "muted small", style: { "margin-top": ".3rem" }, text: "впевненість: " + (dec.confidence ? CONF_UK[dec.confidence] || dec.confidence : "—") }),
        srcLine("bonus/decision.csv", "ключі " + dec.evidence_keys.split("|").join(", "))));
    }
    var ev = evidenceFor(c);
    if (ev.length) right.appendChild(evidenceCard(c, ev, dec));
    grid.appendChild(left);
    grid.appendChild(right);
    root.appendChild(grid);
    if (b.moa) {
      root.appendChild(spacer());
      root.appendChild(srcLine("повний розбір експерта: bonus/moa.md"));
    }
  }
  function evidenceCard(c, ev, dec) {
    var tally = {};
    ev.forEach(function (r) { tally[r.relation] = (tally[r.relation] || 0) + 1; });
    var cited = dec ? dec.evidence_keys.split("|").filter(Boolean) : [];
    var shown = ev.filter(function (r) { return cited.indexOf(c + "+" + r.ec + "+" + r.feature_id) >= 0; });
    var order = ["support", "conflict", "mixed", "unmapped"];
    function table(rows) {
      return h("div", { class: "table-wrap" }, h("table", { class: "small" }, h("thead", null, h("tr", null, ["EC", "Ознака", "X: Δ · знак", "Референси", "Зв'язок"].map(function (x) { return h("th", { text: x }); }))),
        h("tbody", null, rows.map(function (r) {
          var d = Number(r.x_delta);
          return h("tr", null, h("td", { text: r.ec }), h("td", { text: bfeatUk(r.feature_id) }),
            h("td", null, isFinite(d) ? fmt(d, 1, true) : r.x_delta, " · " + (DIR_UK[r.x_sign] || r.x_sign)),
            h("td", { class: "small", text: refSignUk(r.ref_sign) }),
            h("td", null, h("span", { class: "badge b-rel-" + r.relation, text: RELATION_UK[r.relation] || r.relation }), r.contradiction ? h("div", { class: "muted small", text: noteUk(r.contradiction) }) : null));
        }))));
    }
    var summary = order.filter(function (k) { return tally[k]; }).map(function (k) { return RELATION_UK[k] + " " + tally[k]; }).join(" · ");
    var more = ev.slice().sort(function (p, q) { return order.indexOf(p.relation) - order.indexOf(q.relation) || (p.ec < q.ec ? -1 : p.ec > q.ec ? 1 : p.feature_id < q.feature_id ? -1 : 1); });
    return card("Лічені докази", h("span", { class: "muted small", text: ev.length + " рядків: " + summary }),
      shown.length ? [h("h3", { style: { margin: "0 0 .3rem" }, text: "Рядки, на які спирається рішення" }), table(shown)] : h("p", { class: "muted small", text: "Рішення не цитує рядків таблиці доказів." }),
      h("details", { class: "fig", style: { "margin-top": ".6rem" } }, h("summary", { text: "Усі рядки класу " + c + " (на користь, проти, змішано, без відповідника)" }), table(more)),
      srcLine("bonus/evidence.csv"));
  }

  // ---- leader versus alternative ----
  function classCompounds(cls) {
    var seen = {}, out = [];
    bj().comp.forEach(function (r) {
      if (r.class_id === cls && r.edge_rule === "applied" && r.cutoff === PRIMARY_CUT && r.pattern === PRIMARY) out.push(r);
    });
    out.sort(function (p, q) { return p.dataset < q.dataset ? 1 : p.dataset > q.dataset ? -1 : p.ref_compound < q.ref_compound ? -1 : 1; });
    return out.filter(function (r) { var k = r.dataset + r.ref_compound; if (seen[k]) return false; seen[k] = 1; return true; });
  }
  function magRow(cls, scenario, scale) {
    return D.bonus.joint.magnitude.find(function (r) { return r.class_id === cls && r.scenario === scenario && r.scale === scale; }) || null;
  }
  function retainedText(b, cls) {
    var reg = b.assessment && b.assessment.count_regime;
    var per = reg && (reg.references_retained_pct || {})[cls];
    if (!per) return h("span", { class: "muted", text: "немає" });
    return h("span", null, SRC.filter(function (s) { return per[s]; }).map(function (s, i) { return [i ? " · " : "", h("b", { text: s + " " }), fmt(per[s][0], 1) + "–" + fmt(per[s][1], 1) + " %"]; }));
  }
  function renderCvd(root, b) {
    var a = b.assessment;
    var lead = a && a.leading_hypothesis, alt = a && a.main_alternative;
    if (!lead || !alt) { root.appendChild(empty("Немає пари лідер–альтернатива", "Для порівняння потрібні підтверджена провідна гіпотеза і головна альтернатива в assessment.json.")); return; }
    var pair = [lead, alt];
    var jd = {};
    b.joint.decision.forEach(function (d) { jd[d.class_id] = d; });
    root.appendChild(h("p", { class: "callout", text: "Провідна гіпотеза (клас " + lead + ") і головна альтернатива (клас " + alt + ") поставлені поруч. Дані ті самі, що на інших вкладках; позиції експерта внизу пояснюють, що саме їх розрізняє і чого вимір X розрізнити не дозволяє." }));
    root.appendChild(spacer(".8rem"));
    function row(label, cell) { return h("tr", null, h("th", { class: "rowh", scope: "row", text: label }), pair.map(function (c) { return h("td", null, cell(c)); })); }
    var rows = [];
    SRC.forEach(function (s) { rows.push(row("Лунки з основним патерном · " + s, function (c) { return shareEl(S("applied", c, s, PRIMARY, "well")); })); });
    rows.push(row("Ще й максимум ДНК нижчий · обидва джерела", function (c) { return shareEl(S("applied", c, "ALL", "with_max", "well")); }));
    SRC.forEach(function (s) { rows.push(row("Сполуки, що проходять " + PRIMARY_CUT + " · " + s, function (c) { return shareEl(S("applied", c, s, PRIMARY, "compound", PRIMARY_CUT)); })); });
    rows.push(row("Підгрупи (лунки з патерном)", function (c) {
      var subs = [], seen = {};
      bj().sum.forEach(function (r) { if (r.scope === "subgroup" && r.edge_rule === "applied" && r.class_id === c && r.pattern === PRIMARY && r.unit === "well" && r.dataset !== "ALL" && !seen[r.subgroup]) { seen[r.subgroup] = 1; subs.push(r.subgroup); } });
      return h("div", { class: "sublist" }, subs.map(function (sg) { return h("div", null, h("b", { text: subgroupUk(sg) }), " ", SRC.map(function (s) { return [h("span", { class: "keysrc", text: s }), shareEl(SG("applied", c, sg, s, PRIMARY, "well")), " "]; })); }));
    }));
    rows.push(row("Збереження клітин у референсах", function (c) { return retainedText(b, c); }));
    var reg = a.count_regime;
    rows.push(row("Найближча за розміром зміни лунка", function (c) {
      var m = magRow(c, "all", 10);
      if (!m || m.min_distance === null) return h("span", { class: "na", text: "немає" });
      return h("span", null, h("b", { text: m.nearest_compound }), " (" + m.nearest_dataset + ", доза " + m.nearest_dose + "), клітин " + pctTxt(m.nearest_count_pct, 0) + ", відстань " + fmt(m.min_distance, 2) + ", у топ-10: " + m.in_top);
    }));
    root.appendChild(card("Порівняння " + lead + " і " + alt, h("span", { class: "muted small", text: "зріз: базові LINCS (A549) і JUMP (U2OS) · правило краю застосовано · X EC80: ядер " + (reg ? pctTxt(reg.x_nuclei_pct_dmso_ec80) : "немає") }),
      h("div", { class: "table-wrap" }, h("table", { class: "cvd" }, h("thead", null, h("tr", null, h("th", { text: "Показник" }), pair.map(function (c) { return h("th", { class: c === lead ? "is-lead" : null }, "Клас " + c + " · " + CLASS_NAMES[c]); }))), h("tbody", null, rows)))));
    root.appendChild(spacer());
    var comps = h("div", { class: "grid cols-2e" }, pair.map(function (c) {
      var list = classCompounds(c);
      return card("Сполуки класу " + c + " (джерело · сполука · дози, що пройшли)", null, h("ul", { class: "keylist" }, list.map(function (r) {
        return h("li", null, h("span", { class: "keysrc", text: r.dataset }), h("span", { class: "mono", text: " " + r.ref_compound + " " }), "дози ", h("b", { text: r.n_doses_passed + "/" + r.n_doses }), " · лунки ", h("b", { text: r.n_obs_passed + "/" + r.n_obs }), " · ", h("span", { class: "badge " + (r.passed ? "b-correct" : "b-neutral"), text: r.passed ? "проходить " + PRIMARY_CUT : "не проходить" }));
      })));
    }));
    root.appendChild(comps);
    root.appendChild(spacer());
    root.appendChild(h("div", { class: "grid cols-2e" }, pair.map(function (c) {
      return card("Позиція експерта · " + c, jd[c] ? stanceBadge(jd[c].stance, true) : null, h("p", { class: "reason", text: jd[c] ? plain(jd[c].reason) : "—" }));
    })));
    if (b.extended_v4) {
      root.appendChild(spacer());
      root.appendChild(v4SubgroupsSplitCard(b));
    }
  }

  // ---- robustness tab ----
  function sensRow(scenario, ds, cls, unit) {
    return bj().sens.find(function (r) { return r.scenario === scenario && r.dataset === ds && r.class_id === cls && r.unit === unit; }) || null;
  }
  function pairCell(r) { return r ? shareEl({ passed: r.passed, total: r.total, unit: r.unit, cutoff: r.unit === "compound" ? PRIMARY_CUT : "", ci_low: null, ci_high: null }) : shareEl(null); }
  function leaveOneOut(b) {
    var st = state.bo;
    var a = b.assessment;
    var ids = classIds();
    if (ids.indexOf(st.rcls) < 0) st.rcls = (a && a.leading_hypothesis) || ids[0];
    var list = classCompounds(st.rcls);
    var scenarios = [{ name: "baseline", label: "усі сполуки класу" }].concat(list.map(function (r) { return { name: "leave_out:" + r.dataset + ":" + r.ref_compound, label: "без " + r.ref_compound + " (" + r.dataset + ")", changed: r.dataset }; }));
    var t = h("table", { class: "matrix" }, h("thead", null, h("tr", null, h("th", { text: "Сценарій" }), SRC.map(function (s) { return h("th", { text: s + " · лунки" }); }), SRC.map(function (s) { return h("th", { text: s + " · сполуки " + PRIMARY_CUT }); }))),
      h("tbody", null, scenarios.map(function (sc) {
        return h("tr", { class: sc.name === "baseline" ? "primary" : null }, h("td", { text: sc.label }),
          SRC.map(function (s) { return h("td", null, pairCell(sensRow(sc.name, s, st.rcls, "well"))); }),
          SRC.map(function (s) { return h("td", null, pairCell(sensRow(sc.name, s, st.rcls, "compound"))); }));
      })));
    return card("Виключення однієї сполуки класу", h("div", { class: "row" }, baseSliceTag(), boSeg("Клас", "rcls", ids.map(function (c) { return { value: c, label: c }; }))),
      h("div", { class: "table-wrap" }, t),
      how("Основний патерн, правило краю застосовано, поріг " + PRIMARY_CUT + ". Якщо після виключення джерело лишається без сполук класу, результат 0/0 — це відсутність даних, а не нуль збігів."));
  }
  // every table of the base analysis names its slice, so it cannot be read as the extended one
  function baseSliceTag() { return h("span", { class: "muted small", text: "зріз: базові LINCS (A549) і JUMP (U2OS)" }); }
  // where the base slice has no wells of a class in the count window, say whether the extended slices have them
  function windowGapNote(b) {
    var v = b.extended_v4;
    if (!v) return null;
    var out = [];
    classIds().forEach(function (c) {
      var empty = SRC.every(function (src) { var r = sensRow("count_60_110", src, c, "well"); return !r || !r.total; });
      if (!empty) return;
      var found = v.slices.filter(function (x) { var d = x.classes[c]; return !/^v3/.test(x.id) && d && d.win60_110_total > 0; })
        .map(function (x) { return "«" + sliceUk(x.id) + "» — " + x.classes[c].win60_110_passed + " із " + x.classes[c].win60_110_total; });
      out.push("Клас " + c + " у базовому зрізі не має лунок у вікні, тому тут 0/0. " + (found.length ? "У розширених зрізах такі лунки є: " + found.join("; ") + " з основним патерном." : "У розширених зрізах таких лунок теж немає."));
    });
    return out.length ? h("p", { class: "callout", role: "note", style: { "margin-top": ".6rem" }, text: out.join(" ") + " Таблиця розширених зрізів — у підрозділі «Спільний патерн»." }) : null;
  }
  function countWindow(b) {
    var rows = classIds().map(function (c) {
      return h("tr", null, h("td", null, h("b", { text: c }), " " + (CLASS_NAMES[c] || "").split(",")[0]),
        SRC.map(function (s) { return h("td", null, pairCell(sensRow("baseline", s, c, "well"))); }),
        SRC.map(function (s) { return h("td", null, pairCell(sensRow("count_60_110", s, c, "well"))); }),
        SRC.map(function (s) { return h("td", null, pairCell(sensRow("count_60_110", s, c, "compound"))); }));
    });
    var t = h("table", { class: "matrix" }, h("thead", null,
      h("tr", null, h("th", { rowspan: 2, text: "Клас" }), h("th", { colspan: 2, class: "grp", text: "Усі лунки · лунки" }), h("th", { colspan: 2, class: "grp", text: "Вікно 60–110 % ядер · лунки" }), h("th", { colspan: 2, class: "grp", text: "Вікно 60–110 % · сполуки " + PRIMARY_CUT })),
      h("tr", null, SRC.concat(SRC, SRC).map(function (s) { return h("th", { class: "sub", text: s }); }))), h("tbody", null, rows));
    return card("Вікно числа клітин: 60–110 % ядер DMSO", baseSliceTag(), h("div", { class: "table-wrap" }, t), windowGapNote(b),
      how("Лунки, що зберігають близьку до X частку клітин (X EC80 ≈ " + pctTxt((b.assessment.count_regime || {}).x_nuclei_pct_dmso_ec80, 0) + "). Клас без лунок у вікні має 0/0: його режим числа клітин у референсах несумісний з X, перевірити патерн там неможливо."));
  }
  function noEdge(b) {
    var rows = classIds().map(function (c) {
      return h("tr", null, h("td", null, h("b", { text: c })),
        ["applied", "not_applied"].map(function (e) { return SRC.map(function (s) { return h("td", null, shareEl(S(e, c, s, PRIMARY, "well"))); }); }));
    });
    var t = h("table", { class: "matrix" }, h("thead", null,
      h("tr", null, h("th", { rowspan: 2, text: "Клас" }), h("th", { colspan: 2, class: "grp", text: "Правило краю застосовано" }), h("th", { colspan: 2, class: "grp", text: "Правило краю не застосовано" })),
      h("tr", null, SRC.concat(SRC).map(function (s) { return h("th", { class: "sub", text: s }); }))), h("tbody", null, rows));
    var ex = ((b.assessment.references || {}).edge_excluded_compounds) || [];
    return card("Без правила краю", baseSliceTag(), h("div", { class: "table-wrap" }, t),
      how("Основний патерн, лунки. Правило краю виключає лунки без контролю на краю планшета." + (ex.length ? " Виключені сполуки: " + ex.join(", ") + "." : "")));
  }
  function magnitudeCard(b) {
    var st = state.bo;
    var rows = b.joint.magnitude.filter(function (r) { return r.scenario === st.magScenario && r.scale === st.magScale; });
    var best = null;
    rows.forEach(function (r) { if (r.min_distance !== null && (best === null || r.min_distance < best)) best = r.min_distance; });
    var scenarios = [];
    var scales = [];
    b.joint.magnitude.forEach(function (r) { if (scenarios.indexOf(r.scenario) < 0) scenarios.push(r.scenario); if (scales.indexOf(r.scale) < 0) scales.push(r.scale); });
    var SC = { all: "усі лунки", count_60_110: "вікно 60–110 %" };
    if (scenarios.indexOf(st.magScenario) < 0) st.magScenario = scenarios[0];
    if (scales.indexOf(st.magScale) < 0) st.magScale = scales[0];
    var t = h("table", null, h("thead", null, h("tr", null, ["Клас", "Кандидатів", "Мін. відстань", "Найближча лунка", "Клітин у ній", "У топ-10 найближчих"].map(function (x, i) { return h("th", { class: i === 1 || i === 2 || i === 4 || i === 5 ? "num" : null, text: x }); }))),
      h("tbody", null, rows.map(function (r) {
        var isBest = r.min_distance !== null && r.min_distance === best;
        return h("tr", { class: isBest ? "is-lead" : null }, h("td", null, h("b", { text: r.class_id }), " " + (CLASS_NAMES[r.class_id] || "").split(",")[0]),
          h("td", { class: "num", text: String(r.n_candidates) }), h("td", { class: "num" }, isBest ? h("b", null, val(r.min_distance, 2)) : val(r.min_distance, 2)),
          h("td", null, r.nearest_compound ? h("span", null, h("span", { class: "mono", text: r.nearest_compound }), " · " + r.nearest_dataset + " · доза " + r.nearest_dose) : h("span", { class: "muted", text: "немає кандидатів" })),
          h("td", { class: "num" }, val(r.nearest_count_pct, 0, " %")), h("td", { class: "num", text: r.in_top + " з 10" }));
      })));
    return card("Перевірка за розміром змін", h("div", { class: "row" }, boSeg("Лунки", "magScenario", scenarios.map(function (x) { return { value: x, label: SC[x] || x }; })), boSeg("Масштаб, п.п.", "magScale", scales.map(function (x) { return { value: x, label: String(x) }; }))),
      h("div", { class: "table-wrap" }, t),
      how("Описова перевірка, нічого не вирішує. Знаки патерну не кажуть, наскільки великі зміни. Тут X при EC80 (медіани % змін площі ядра, середньої і максимальної інтенсивності ДНК, площі клітини) порівняно з кожною обробленою лункою референсу: відстань у одиницях масштабу, менше = ближче. Рядок із найменшою відстанню виділено."));
  }
  function discText(b) {
    var d = b.assessment && b.assessment.discrimination;
    if (!d) return null;
    return { correct: d.correct, of: d.of, base: d.majority_class_share === null ? null : fmt(d.majority_class_share * 100, 0) + " %", x: d.x_nearest_centroid };
  }
  function discriminationCard(b) {
    var d = discText(b), rows = (b.joint.discrimination || []);
    if (!d) return null;
    var known = rows.filter(function (r) { return r.unit === "compound"; });
    var xrow = rows.find(function (r) { return r.unit === "x_ec80"; });
    var weak = (b.assessment.limitations || []).indexOf("signs_do_not_identify_classes") >= 0;
    var t = h("table", { class: "small" }, h("thead", null, h("tr", null, ["Джерело", "Сполука", "Справжній клас", "Прогноз за знаками", "Вірно"].map(function (x) { return h("th", { text: x }); }))),
      h("tbody", null, known.map(function (r) {
        return h("tr", null, h("td", { text: r.dataset }), h("td", { class: "mono", text: r.ref_compound }), h("td", { text: r.class_id }), h("td", { text: r.predicted }),
          h("td", null, h("span", { class: "badge " + (r.correct ? "b-correct" : "b-wrong"), text: r.correct ? "так" : "ні" })));
      })));
    return card("Чи розрізняють ці знаки відомі сполуки?", h("span", { class: "muted small", text: "кожна сполука виключена з навчання" }),
      h("div", { class: "tiles5 three" },
        tile("Вірно за знаками", d.correct + " з " + d.of, "пари «сполука × джерело», сполука виключена з навчання", weak ? "warn" : "none"),
        tile("Базова лінія", d.base || "немає", "частка найбільшого класу: відповідь «завжди цей клас»", "none"),
        tile("Найближчий центроїд X (EC80)", xrow ? "Клас " + xrow.predicted : "—", "не є висновком про X", "none")),
      weak ? h("p", { class: "callout warn", style: { "margin-top": ".7rem" }, text: "Знаки чотирьох вимірів не відрізняють відомі сполуки за класами краще, ніж відповідь «завжди найчисленніший клас». Тому клас, найближчий до X за знаками, не можна читати як визначення механізму. Тут перевіряється роздільність знаків, а не класифікатор X." }) : null,
      h("details", { class: "fig", style: { "margin-top": ".6rem" } }, h("summary", { text: "Усі " + known.length + " пар «сполука × джерело»: справжній клас і прогноз" }), h("div", { class: "table-wrap tall" }, t)),
      srcLine("bonus/joint_discrimination.csv"));
  }
  function renderRobust(root, b) {
    root.appendChild(leaveOneOut(b));
    root.appendChild(spacer());
    root.appendChild(countWindow(b));
    root.appendChild(spacer());
    root.appendChild(noEdge(b));
    root.appendChild(spacer());
    root.appendChild(magnitudeCard(b));
    var dc = discriminationCard(b);
    if (dc) { root.appendChild(spacer()); root.appendChild(dc); }
    if (b.extended_v4) {
      root.appendChild(spacer());
      root.appendChild(v4FerCard(b));
      root.appendChild(spacer());
      root.appendChild(v4DensityResidCard(b));
    }
  }

  // ---- limits and method tab ----
  function limitText(code, b) {
    var a = b.assessment, lead = a.leading_hypothesis;
    var reg = a.count_regime || {};
    var names = lead && b.joint ? uniqueNames(compoundNames(lead)) : [];
    var map = {
      cell_count_regime: function () {
        var per = (reg.references_retained_pct || {})[lead] || {};
        var parts = SRC.filter(function (s) { return per[s]; }).map(function (s) { return fmt(per[s][0], 1) + "–" + fmt(per[s][1], 1) + " % (" + s + ")"; });
        return ["Режим числа клітин", lead && parts.length ? "Референси класу " + lead + " зберігають лише " + parts.join(" і ") + " клітин, а X при EC80 — " + pctTxt(reg.x_nuclei_pct_dmso_ec80) + " ядер. Режими числа клітин різні, тому збіг напрямків не доводить спільного механізму." : "Режими числа клітин у референсах і в X різні (таблиця нижче)."];
      },
      references_incomplete: function () { return ["Референси неповні", "Частину виписок референсів не отримано: порівняння спирається лише на наявні."]; },
      alternatives_not_formally_rejected: function () { return ["Альтернативи не відхилено формально", "Формально відхилено " + a.formally_rejected + " з " + a.of + ". Суперечність за окремою ознакою на EC80 сама по собі не виключає весь клас. Докази для кожного класу наведено у вкладці «За і проти»."]; },
      signs_do_not_identify_classes: function () {
        var d = discText(b);
        return ["Знаки не ідентифікують клас", d ? "При виключенні цілої сполуки правильно класифіковано пар «сполука × джерело»: " + d.correct + " з " + d.of + (d.base ? ", а базова лінія «найчисленніший клас» — " + d.base : "") + ". Отже, збіг знаків X з класом не визначає механізм." + (d.x ? " Найближчий центроїд X — клас " + d.x + ", але це не висновок." : "") : "Знаки не розрізняють відомі сполуки за класами."];
      },
      few_reference_compounds: function () { return ["Мало референсних сполук", lead ? "Провідний клас " + lead + " спирається на " + names.length + " сполуки (" + names.join(", ") + "); що буде, якщо виключити одну з них, показано на вкладці «Стійкість»." : "Мала кількість сполук у класах."]; },
      dependent_observations: function () { return ["Залежні спостереження", "Лунки однієї дози, дози однієї сполуки і сполуки одного класу не є незалежними. Частка лунок (наприклад, 12/12) описує збіг у цих референсах і не є ймовірністю класу."]; },
      cell_line_and_segmentation_differ: function () { return ["Різні клітинні лінії й сегментація", "X виміряно на MDA-MB-231 з власною сегментацією. Референси — LINCS (клітини A549) і JUMP (клітини U2OS) з іншою обробкою зображень і густиною клітин; зіставлення за назвою виміру приблизне."]; }
    };
    return map[code] ? map[code]() : [code, "Обмеження з assessment.json без опису в інтерфейсі."];
  }
  function regimeTable(b) {
    var reg = b.assessment.count_regime;
    if (!reg) return null;
    var per = reg.references_retained_pct || {};
    var t = h("table", null, h("thead", null, h("tr", null, h("th", { text: "Клас" }), SRC.map(function (s) { return h("th", { class: "num", text: s + ", % клітин DMSO (мін–макс)" }); }))),
      h("tbody", null, classIds().map(function (c) {
        return h("tr", { class: c === b.assessment.leading_hypothesis ? "is-lead" : null }, h("td", null, h("b", { text: c }), " " + (CLASS_NAMES[c] || "").split(",")[0]),
          SRC.map(function (s) { var v = (per[c] || {})[s]; return h("td", { class: "num" }, v ? fmt(v[0], 1) + " – " + fmt(v[1], 1) : h("span", { class: "na", text: "немає" })); }));
      })));
    return h("div", null, h("div", { class: "table-wrap" }, t), how("Для порівняння: X при EC80 — " + pctTxt(reg.x_nuclei_pct_dmso_ec80) + " ядер від DMSO."), srcLine("bonus/x_counts.csv"));
  }
  function renderLimits(root, b) {
    // the stage checklist lives here once; the summary keeps only the status line
    if (b.assessment) { root.appendChild(statusPanel(b)); root.appendChild(spacer()); }
    var a = b.assessment;
    if (a) {
      root.appendChild(card("Обмеження висновку", null,
        a.limitations.length ? h("ol", { class: "limits" }, a.limitations.map(function (code) { var t = limitText(code, b); return h("li", null, h("b", { text: t[0] + ". " }), t[1]); })) : h("p", { class: "muted", text: "assessment.json не містить обмежень." }),
        h("p", { class: "callout warn", style: { "margin-top": ".7rem" }, text: "Жодну частку не слід читати як ймовірність класу: 12/12 лунок — це збіг у трьох сполук, а не впевненість у механізмі." }),
        srcLine("bonus/assessment.json, поле limitations")));
      var rt = regimeTable(b);
      if (rt) { root.appendChild(spacer()); root.appendChild(card("Режим числа клітин у референсах і в X", null, rt)); }
      root.appendChild(spacer());
    }
    var steps = [
      ["Вимірювання X", "20 лунок H14–L17: три повтори на EC20, EC50, EC80 і 11 контролів DMSO; 19 вимірів зі свого словника. Правила 4T1 тут не застосовуються."],
      ["Профіль і зміна", "Для кожного виміру: медіана трьох повторів проти DMSO (у z і у відсотках) і положення проти діапазону 11 контролів."],
      ["Знаки референсів", "Для тих самих вимірів у відкритих профілях LINCS і JUMP береться знак зміни проти DMSO свого планшета, окремо для кожної сполуки, дози й джерела."],
      ["Спільний патерн", "Лунка референсу враховується, якщо в ній одночасно збігаються зміни X. Лунки → дози → сполуки → клас: кожен рівень має рівну вагу. Результат — чотири числа n/N, а не ймовірність."],
      ["Перевірки", "Інший поріг правила (1/2, 2/3, 3/4), діапазон DMSO і поріг SD, виключення однієї сполуки, правило краю, вікно числа клітин, близькість за розміром змін."],
      ["Експертна оцінка", "Позицію кожного класу пише експерт на цих таблицях; вона прив'язана до контрольних сум таблиць, і за будь-якої зміни інтерфейс її не показує."]
    ];
    root.appendChild(card("Метод", null, h("ol", { class: "limits" }, steps.map(function (x) { return h("li", null, h("b", { text: x[0] + ". " }), x[1]); }))));
    root.appendChild(spacer());
    var src = b.sources || [];
    var used = ((D.meta.stages || {}).bonus || {}).used || {};
    var files = Object.keys(used).sort();
    root.appendChild(h("div", { class: "grid cols-2e" },
      card("Джерела референсів", null, src.length ? h("ul", { class: "keylist" }, src.map(function (x) { return h("li", null, h("b", { text: x.dataset }), " · клітини " + x.cell_line + " · " + x.timepoint, h("div", { class: "srcs muted small mono", lang: "en", text: x.version }), h("div", { class: "srcs muted small mono", lang: "en", text: x.url })); })) : h("p", { class: "muted", text: "Плану референсів немає: джерела не вказано." })),
      card("Файли цього запуску", h("span", { class: "muted small", text: "контрольні суми з маніфесту" }), files.length ? h("div", { class: "table-wrap short srcs", lang: "en" }, h("table", { class: "small" }, h("tbody", null, files.map(function (n) { return h("tr", null, h("td", { class: "mono", text: "bonus/" + n }), h("td", { class: "mono muted", text: used[n].slice(0, 12) })); })))) : h("p", { class: "muted", text: "—" }))));
    if (!a && b.decision && b.decision.length) { root.appendChild(spacer()); root.appendChild(legacyVerdicts(b)); }
    if (b.extended_v4) {
      root.appendChild(spacer());
      root.appendChild(v4QcAndNextExpCard(b));
    }
  }

  // ---- v4 extended cards (rendered only when bonus/extended_v4.json is verified) ----
  var V4_STANCE_UK = {
    leading: ["провідна гіпотеза", "b-stance-leading"],
    consistent_caveat_dye: ["узгоджена, але можлива конкуренція з барвником", "b-neutral"],
    inactive: ["неактивна", "b-neutral"],
    unresolved_main_alt: ["головна альтернатива", "b-stance-main_alternative"],
    unresolved_secondary: ["вторинна альтернатива", "b-stance-unresolved"],
    unresolved_density: ["невирішена (густина)", "b-stance-unresolved"],
    disfavoured: ["менш підтримується", "b-stance-disfavoured"],
    contradicted: ["суперечить X", "b-wrong"]
  };
  // ---- words for the codes of the extended reference file: one place, used by every card below
  var SUBGROUP_UK = {
    stabilizer: "стабілізатори мікротрубочок", destabilizer: "дестабілізатори мікротрубочок", pan_HDAC: "інгібітори всіх HDAC", classI_HDAC: "інгібітори HDAC класу I",
    TOP1_poison: "отрути TOP1", TOP2_intercalator: "інтеркалятори, отрути TOP2", TOP2_catalytic: "каталітичні інгібітори TOP2", "Aurora (A/B/pan)": "інгібітори кіназ Aurora",
    Aurora: "інгібітори кіназ Aurora", PLK: "інгібітори PLK", HDAC: "інгібітори HDAC", topoisomerase: "інгібітори топоізомераз", mTOR: "інгібітори mTOR", "PLK1 (+BRD4)": "інгібітори PLK1 (і BRD4)", PLK1: "інгібітори PLK1", translation: "інгібітори трансляції",
    mTORC1_2_ATP: "АТФ-конкурентні інгібітори mTOR", mTORC1_rapalog: "рапалоги (mTORC1)"
  };
  function subgroupUk(x) { return SUBGROUP_UK[x] || x; }
  // "D:PLK1" -> "інгібітори PLK1 (клас D)"
  function subRefUk(x) {
    var m = /^([A-E]):([^\s(]+)\s*(?:\((.*)\))?$/.exec(x);
    if (!m) return plain(x);
    return subgroupUk(m[2]) + " (клас " + m[1] + (m[3] ? "; " + plain(m[3]) : "") + ")";
  }
  function sliceUk(id) {
    if (id === "v3_LINCS") return "Базовий LINCS · A549";
    if (id === "v3_JUMP") return "Базовий JUMP · U2OS";
    if (id === "v3_LINCS_JUMP") return "Базові LINCS і JUMP";
    var m = /^LINCS_B(\d)_([A-Z0-9]+)_(\d+)H$/.exec(id);
    return m ? "LINCS, серія " + m[1] + " · " + m[2] + " · " + m[3] + " год" : plain(id);
  }
  var RULE_UK = [
    [/^LOCO_unanimous_exact3/, "Одностайно за трьома ознаками: площа ядра, середня інтенсивність ДНК, площа клітини"],
    [/^LOCO_unanimous_exact4/, "Одностайно за чотирма ознаками: ті самі три і максимальна інтенсивність ДНК"],
    [/^LOCO_majority23_exact4/, "Більшістю у дві третини за чотирма ознаками"],
    [/^Direct_pattern_with_mito/, "Пряме правило з ознакою Mito (2 з 3) для класу C"]
  ];
  function ruleUk(x) { var r = RULE_UK.find(function (p) { return p[0].test(x); }); return r ? r[1] : plain(x); }
  var PLAIN = [
    [/single-cell IntegratedIntensity_DNA/g, "сумарної інтенсивності ДНК окремих клітин"], [/IntegratedIntensity_DNA|int_DNA/g, "сумарна інтенсивність ДНК"],
    [/([Кк])онфлікт v3 B\+EC80\+x003/g, "$1онфлікт базового набору для класу B на EC80 за середньою інтенсивністю ДНК"],
    [/Базовий зріз v3/g, "Базовий зріз"], [/у v3 LINCS/g, "у базовому наборі LINCS"], [/^v3:/, "Базовий набір:"], [/^v3 перенос/, "Базовий набір, перенос"], [/\(v3 та/g, "(базовий набір та"],
    [/\bv3\b/g, "базового набору"], [/\bv4\b/g, "розширеного аналізу"], [/JUMP_RICH/g, "JUMP"], [/\bCHX\b/g, "cycloheximide"], [/по x004/g, "за максимальною інтенсивністю ДНК"],
    [/падіння x004/g, "падіння максимальної інтенсивності ДНК"], [/\bx004\b/g, "максимальна інтенсивність ДНК"], [/\bx003\b/g, "середня інтенсивність ДНК"], [/\bx002\b/g, "площа ядра"], [/\bx006\b/g, "площа клітини"],
    [/x002×x003/g, "площа ядра × середня інтенсивність ДНК"], [/med x002/g, "медіана площі ядра"], [/med площа ядра/g, "медіана площі ядра"], [/x004↑/g, "максимальна інтенсивність ДНК зростає"], [/x004↓/g, "меншою максимальною інтенсивністю ДНК"],
    [/x005/g, "число клітин"], [/x010 AGP/g, "органел на клітину, AGP"], [/x014 RNA/g, "органел на клітину, RNA"],
    [/узгодженість трійки й with_max/g, "узгодженість основного патерну, зокрема з максимумом ДНК"], [/(\d+ із \d+|\d+\/\d+) трійк[аиу]/g, "$1 з основним патерном"],
    [/\bwith_max\b/g, "з максимумом ДНК"], [/трійк[ауи]/g, "основний патерн"], [/clipped %/g, "обмежені %"],
    [/B([12])_(A549|MCF7|U2OS)/g, "серії $1 ($2)"], [/Batch ([12])/g, "серії $1"], [/\bB([12])\b/g, "серія $1"], [/5 розш\. LINCS/g, "п'яти розширених зрізах LINCS"],
    [/HDACi/g, "інгібітори HDAC"], [/\bCPT\b/g, "camptothecin"], [/CHX\/HHT\/emetine/g, "cycloheximide, homoharringtonine, emetine"], [/\bHHT\b/g, "homoharringtonine"],
    [/classI_HDAC/g, "інгібітори HDAC класу I"], [/TOP1-лунок/g, "лунок з отрутами TOP1"], [/АТФ-mTOR/g, "АТФ-конкурентні інгібітори mTOR"],
    [/MWU p/g, "p за критерієм Манна — Вітні"], [/\bratio\b/g, "відношення"], [/QC:/g, "Контроль якості:"], [/FER (\d+) %/g, "хибних відхилень $1 %"], [/FER/g, "частка хибних відхилень"],
    [/\(РМЖ\)/g, "(рак молочної залози)"], [/Лінія РМЖ/g, "Лінія раку молочної залози"], [/топ-7/g, "сім"], [/majority 2\/3/g, "правило більшості у дві третини"],
    [/перенос/g, "перенесення"], [/Проксі/g, "Оцінка"], [/Макс\./g, "Максимальна"], [/сер\. DMSO/g, "середнього DMSO"], [/слабкий\/неактивний/g, "слабкий або неактивний"],
    [/A\/B\/pan/g, "A, B, усі"], [/(\d)%/g, "$1 %"], [/\bnan\b/g, "немає даних"], [/H01–H06 біля краю/g, "лунки H01–H06 біля краю планшета"]
  ];
  // free text of the reference file in words: codes of features, versions and rules are spelled out
  function plain(t) {
    return PLAIN.reduce(function (acc, p) { return acc.replace(p[0], p[1]); }, String(t === null || t === undefined ? "" : t))
      .replace(/\bx0[01]\d\b/g, function (m) { return "ознаки «" + bfeatUk(m) + "»"; });
  }
  // classes are told apart by the letter inside the mark; graphite marks the leading class (red and blue mean sign, teal means clickable)
  var V4_LEAD_CLASS = "C";

  function v4TwoTierCard(b) {
    var v = b.extended_v4, tv = v.two_tier_verdict, sc = v.dataset_scope, f = tv.formal_loco_safe;
    var soft = v.fer_audit.filter(function (r) { return /majority/.test(r.rule) && /^v3/.test(r.scope); })[0];
    var none = f.rejected === 0;
    var left = h("div", { class: "v4-tier" },
      h("h3", { text: "Рівень 1. Суворе правило" }),
      h("p", null, "Клас вважаємо відхиленим, лише коли знаки змін у референсах суперечать X за кожного почергового вилучення однієї сполуки. " +
        (none ? "За цим правилом не відхилено жодної з " + ["", "", "двох", "трьох", "чотирьох", "п'яти"][f.of] + " альтернатив" : "За цим правилом відхилено " + f.rejected + " з " + f.of + " альтернатив") +
        ", тому етап лишається " + (f.status === "complete" ? "повним" : "неповним") + "."),
      h("p", { class: "small muted", text: "Правило обережне: справжній клас воно хибно відхиляє у " + fmt(f.fer_range_pct[0], 1) + "–" + fmt(f.fer_range_pct[1], 1) + " % перевірок" +
        (soft ? ", тоді як м'якше правило більшості — у " + fmt(soft.fer_pct, 1) + " %." : ".") }));
    var subs = tv.convergent_excluded_subgroups.filter(function (x) { return tv.convergent_excluded_classes.indexOf(x.split(":")[0]) < 0; });
    // the window claim is the expert's own (slide_claims.c_window): the slice with the highest raw share is the one the expert flags as dye-competition risk
    var lead = tv.leading_class, cw = /(\d+)\/(\d+) трійка/.exec((v.slide_claims || {}).c_window || "");
    var win = cw && /U2OS/.test(v.slide_claims.c_window) && /CPT/.test(v.slide_claims.c_window) ? { passed: cw[1], total: cw[2] } : null;
    var right = h("div", { class: "v4-tier" },
      h("h3", { text: "Рівень 2. Зведення незалежних наборів" }),
      h("p", null, "У " + sc.slices_total + " зрізах (" + sc.lincs_plates + " планшетів LINCS і " + sc.jump_rich_files + " " + plUk(sc.jump_rich_files, "файл", "файли", "файлів") + " JUMP) дані послідовно суперечать X для класу " + tv.convergent_excluded_classes.join(", ") +
        (subs.length ? " і для підгруп: " + subs.map(subRefUk).join(", ") : "") + ". Формально їх не відхилено: це узгоджена картина, а не доказ."),
      h("p", null, "Не виключено: " + tv.unresolved_alternatives.map(subRefUk).join("; ") + "." +
        (win ? " Для провідного класу " + lead + " прогалину частково закрито: camptothecin на клітинах U2OS за 24 год дає основний патерн у " + win.passed + " із " + win.total + " лунок, де лишається 60–110 % клітин." : "")));
    return card("Два рівні висновку", h("span", { class: "muted small", text: "розширений набір референсів" }),
      h("div", { class: "grid cols-2e" }, left, right), srcLine("bonus/extended_v4.json"));
  }

  function v4OrganellesCard(b) {
    var q = b.extended_v4.x_organelles_qc, dp = q.dna_proxy;
    var rows = q.ec80_rows.map(function (r) {
      var tone = r.feature_id === "x008" ? "b-wrong" : (r.n_outside_dmso === 3 ? "b-correct" : "b-neutral");
      return h("tr", null,
        h("td", null, featCell(bfeatUk(r.feature_id), r.label)),
        h("td", { class: "small", text: plain(r.role_uk) }),
        h("td", { class: "num" }, h("b", null, r.pct_vs_dmso_med === null ? "немає" : fmt(r.pct_vs_dmso_med, 2, true) + " %")),
        h("td", { class: "num small", text: (r.z_score === null ? "немає" : fmt(r.z_score, 2, true)) + " / " + (r.robust_z === null ? "немає" : fmt(r.robust_z, 2, true)) }),
        h("td", { class: "num" }, h("span", { class: "badge " + tone, text: r.n_outside_dmso + "/3" })),
        h("td", { class: "num small", text: r.mwu_p_exact === null ? "немає" : fmt(r.mwu_p_exact, 4) }),
        h("td", { class: "num small", text: r.bh_fdr_19 === null ? "немає" : fmt(r.bh_fdr_19, 4) }));
    });
    return card("Ознаки X без пари в референсах і перевірка якості (EC80)",
      h("span", { class: "muted small", text: "зведені показники, без значень окремих лунок" }),
      h("div", { class: "table-wrap" }, h("table", { class: "small" },
        h("thead", null, h("tr", null, ["Ознака", "Що вимірює", "Зміна медіани", "z / стійкий z", "Лунок поза діапазоном DMSO", "p, критерій Манна — Вітні", "p з поправкою на 19 ознак"].map(function (x, i) { return h("th", { class: i >= 2 ? "num" : null, text: x }); }))),
        h("tbody", null, rows))),
      h("p", { class: "callout warn", style: { "margin-top": ".6rem" }, text: plain(dp.note_uk) }), srcLine("bonus/extended_v4.json"));
  }

  function v4IntDnaScatter(sl, proxyPct) {
    var W = 460, H = 260, ml = 56, mr = 18, mt = 20, mb = 38;
    var pw = W - ml - mr, ph = H - mt - mb;
    var pts = [];
    classIds().forEach(function (c) {
      var d = sl.classes[c];
      if (d && d.med_x002_pct !== null && d.med_int_dna_pct !== null) {
        pts.push({ c: c, x: d.med_x002_pct, y: d.med_int_dna_pct });
      }
    });
    if (!pts.length) return h("p", { class: "muted small", text: "Для цього зрізу сумарну інтенсивність ДНК не виміряно: вона є у JUMP і в п'яти розширених зрізах LINCS." });
    var xs = pts.map(function (p) { return p.x; }).concat([0, 8.9, -15, 35]);
    var ys = pts.map(function (p) { return p.y; }).concat([0, proxyPct, -15, 60]);
    var xmin = Math.min.apply(null, xs) - 6, xmax = Math.max.apply(null, xs) + 10;
    var ymin = Math.min.apply(null, ys) - 10, ymax = Math.max.apply(null, ys) + 12;
    var sx = function (v) { return ml + ((v - xmin) / (xmax - xmin)) * pw; };
    var sy = function (v) { return mt + ph - ((v - ymin) / (ymax - ymin)) * ph; };
    var svg = s("svg", { class: "v4-scatter", viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": "Площа ядра проти сумарної інтенсивності ДНК" });
    svg.appendChild(s("rect", { x: ml, y: mt, width: pw, height: ph, fill: "#FFFFFF", stroke: "#DDE3E8" }));
    svg.appendChild(s("line", { x1: ml, y1: sy(0), x2: ml + pw, y2: sy(0), stroke: "#D3DAE0", "stroke-dasharray": "3,3" }));
    svg.appendChild(s("line", { x1: sx(0), y1: mt, x2: sx(0), y2: mt + ph, stroke: "#D3DAE0", "stroke-dasharray": "3,3" }));
    svg.appendChild(s("line", { x1: ml, y1: sy(proxyPct), x2: ml + pw, y2: sy(proxyPct), stroke: "#1F6FB2", "stroke-width": 1.6, "stroke-dasharray": "5,4" }));
    svg.appendChild(s("text", { x: ml + pw - 4, y: sy(proxyPct) - 5, "text-anchor": "end", style: { fill: "#1F6FB2", "font-size": "14px", "font-weight": 600 } }, "X: площа ядра × середня інтенсивність ДНК = +" + fmt(proxyPct, 2) + " %"));
    svg.appendChild(s("circle", { cx: sx(8.9), cy: sy(proxyPct), r: 6, fill: "#FFFFFF", stroke: "#0B2233", "stroke-width": 2.2 }));
    svg.appendChild(s("text", { x: sx(8.9) + 9, y: sy(proxyPct) + 13, style: { fill: "#0B2233", "font-size": "14px", "font-weight": 700 } }, "X (EC80)"));
    pts.forEach(function (p) {
      var lead = p.c === V4_LEAD_CLASS;
      svg.appendChild(s("circle", { cx: sx(p.x), cy: sy(p.y), r: 11, fill: lead ? "#00857C" : "#FFFFFF", stroke: lead ? "#FFFFFF" : "#5A6B7A", "stroke-width": 1.5 },
        s("title", null, "Клас " + p.c + ": площа ядра " + fmt(p.x, 1, true) + " %, сумарна інтенсивність ДНК " + fmt(p.y, 1, true) + " %")));
      svg.appendChild(s("text", { x: sx(p.x), y: sy(p.y) + 5, "text-anchor": "middle", style: { fill: lead ? "#FFFFFF" : "#0B2233", "font-size": "14px", "font-weight": 700 } }, p.c));
    });
    svg.appendChild(s("text", { x: ml + pw / 2, y: H - 8, "text-anchor": "middle", style: { fill: "#5A6B7A", "font-size": "14px" } }, "Площа ядра, медіана зміни, %"));
    svg.appendChild(s("text", { x: 15, y: mt + ph / 2, "text-anchor": "middle", transform: "rotate(-90 15 " + (mt + ph / 2) + ")", style: { fill: "#5A6B7A", "font-size": "14px" } }, "Сумарна інтенсивність ДНК, медіана зміни, %"));
    return svg;
  }

  function v4ExtendedSlicesCard(b) {
    var v = b.extended_v4, slices = v.slices;
    var cur = slices.find(function (x) { return x.id === state.bo.v4Slice; }) || slices[slices.length - 1];
    state.bo.v4Slice = cur.id;
    var rows = classIds().map(function (c) {
      var d = cur.classes[c];
      return h("tr", { class: c === "C" ? "is-lead" : null },
        h("td", null, h("b", { text: c })),
        h("td", { class: "num", text: d.triplet_passed + "/" + d.triplet_total }),
        h("td", { class: "num", text: d.with_max_passed + "/" + d.with_max_total }),
        h("td", { class: "num", text: d.win60_110_passed + "/" + d.win60_110_total }),
        h("td", { class: "num", text: d.med_ret_pct === null ? "немає" : fmt(d.med_ret_pct, 1) + " %" }),
        h("td", { class: "num", text: d.med_x002_pct === null ? "немає" : fmt(d.med_x002_pct, 1, true) + " %" }),
        h("td", { class: "num", text: d.med_int_dna_pct === null ? "немає" : fmt(d.med_int_dna_pct, 1, true) + " %" }));
    });
    var tbl = h("div", { class: "table-wrap" }, h("table", { class: "small" },
      h("thead", null, h("tr", null, ["Клас", "Основний патерн", "З максимумом ДНК", "У вікні 60–110 % ядер", "Клітин, медіана", "Площа ядра, медіана", "Сумарна інтенсивність ДНК, медіана"].map(function (x, i) { return h("th", { class: i ? "num" : null, text: x }); }))),
      h("tbody", null, rows)));
    var chartBox = h("div", null, v4IntDnaScatter(cur, v.x_organelles_qc.dna_proxy.x002_times_x003_pct),
      h("p", { class: "muted small", style: { "margin-top": ".35rem" }, text: "Примітка зрізу: " + plain(cur.note) }));
    return card("Сім зрізів референсів: два базові і п'ять розширених",
      h("span", { class: "muted small", text: plain(cur.cell_line) + " · " + cur.timepoint }),
      boSeg("Зріз", "v4Slice", slices.map(function (x) { return { value: x.id, label: sliceUk(x.id) }; })),
      spacer(".6rem"),
      h("div", { class: "grid cols-2e" }, tbl, chartBox),
      how("Дріб — лунки класу з патерном до всіх його лунок у зрізі. Основний патерн: площа ядра більша, середня інтенсивність ДНК нижча, площа клітини більша, ніж у DMSO. «0/0» означає, що лунок у цьому зрізі немає, а не нуль збігів."),
      srcLine("bonus/extended_v4.json"));
  }

  function v4SubgroupsSplitCard(b) {
    var rows = b.extended_v4.subgroups.map(function (sg) {
      var st = V4_STANCE_UK[sg.stance_v4] || [sg.stance_v4, "b-neutral"];
      return h("tr", null,
        h("td", null, h("b", { text: sg.class_id }), " · " + subgroupUk(sg.subgroup)),
        h("td", null, h("span", { class: "badge " + st[1], text: st[0] })),
        h("td", { class: "num", text: sg.ext_triplet + "/" + sg.ext_wells }),
        h("td", { class: "num", text: sg.ext_with_max + "/" + sg.ext_wells }),
        h("td", { class: "num small", text: sg.int_dna_range_uk }),
        h("td", { class: "small", text: plain(sg.note_uk) }));
    });
    return card("Підгрупи класів A–E у розширеному наборі LINCS",
      h("span", { class: "muted small", text: b.extended_v4.subgroups.length + " підгруп · п'ять розширених зрізів" }),
      h("div", { class: "table-wrap" }, h("table", { class: "small" },
        h("thead", null, h("tr", null, ["Клас · підгрупа", "Оцінка", "Основний патерн", "З максимумом ДНК", "Сумарна інтенсивність ДНК", "Коментар"].map(function (x, i) { return h("th", { class: i >= 2 && i <= 4 ? "num" : null, text: x }); }))),
        h("tbody", null, rows))), srcLine("bonus/extended_v4.json"));
  }

  function v4FerCard(b) {
    var v = b.extended_v4;
    var ferRows = v.fer_audit.map(function (r) {
      return h("tr", { class: r.safe_le_15 ? null : "v4-row-bad" },
        h("td", { class: "small", text: sliceUk(r.scope) }),
        h("td", { class: "small", text: ruleUk(r.rule) }),
        h("td", { class: "num" }, h("b", null, fmt(r.fer_pct, 1) + " %"), " (" + r.true_rejected + "/" + r.true_total + ")"),
        h("td", { class: "num small", text: r.other_rejected + "/" + r.other_total }),
        h("td", { class: "num small", text: plain(r.fer_e) }),
        h("td", null, h("span", { class: "badge " + (r.safe_le_15 ? "b-correct" : "b-wrong"), text: r.safe_le_15 ? "безпечне, до 15 %" : "небезпечне" })));
    });
    var bars = v.loco_benchmarks.map(function (m) {
      var cls = m.lift_pp >= 0 ? "pos" : "neg";
      return h("div", { class: "v4-bar-row" },
        h("span", { class: "small", text: plain(m.label) }),
        h("span", { class: "v4-track" },
          h("i", { class: "v4-fill " + cls, style: { width: Math.min(100, m.accuracy_pct) + "%" } }),
          h("i", { class: "v4-base", style: { left: Math.min(100, m.baseline_pct) + "%" }, title: "Вгадування найчисленнішого класу: " + fmt(m.baseline_pct, 1) + " %" })),
        h("span", { class: "num small" }, h("b", null, fmt(m.accuracy_pct, 1) + " %"), " (" + fmt(m.lift_pp, 1, true) + ")"));
    });
    return card("Як часто правило відхиляє справжній клас",
      h("span", { class: "muted small", text: "сполуку, яку перевіряють, вилучено з навчання" }),
      h("div", { class: "table-wrap" }, h("table", { class: "small" },
        h("thead", null, h("tr", null, ["Зріз", "Правило відхилення", "Хибно відхилено справжній клас", "Відхилено інші класи", "Хибно для класу E", "Оцінка"].map(function (x, i) { return h("th", { class: i >= 2 && i <= 4 ? "num" : null, text: x }); }))),
        h("tbody", null, ferRows))),
      spacer(".7rem"),
      h("h3", { text: "Частка правильно названих класів (вертикальна мітка — вгадування найчисленнішого класу)" }),
      h("div", { class: "v4-bars" }, bars), srcLine("bonus/extended_v4.json"));
  }

  function v4DensityResidCard(b) {
    var rows = b.extended_v4.density_residualization.map(function (r) {
      return h("tr", { class: (r.dataset === "LINCS" && (r.class_id === "C" || r.class_id === "E")) ? "is-lead" : null },
        h("td", { text: r.dataset }),
        h("td", null, h("b", { text: r.class_id })),
        h("td", { class: "num", text: String(r.n_wells) }),
        h("td", { class: "num", text: r.raw_triplet + "/" + r.n_wells }),
        h("td", { class: "num" }, h("b", null, r.resid_triplet + "/" + r.n_wells)),
        h("td", { class: "num small", text: r.raw_with_max + " → " + r.resid_with_max }),
        h("td", { class: "num small", text: fmt(r.med_resid_x002_pct, 1, true) + " %" }),
        h("td", { class: "num small", text: fmt(r.med_resid_x006_pct, 1, true) + " %" }));
    });
    return card("Поправка на густину клітин у контролі (базові LINCS і JUMP)", null,
      h("div", { class: "table-wrap" }, h("table", { class: "small" },
        h("thead", null, h("tr", null, ["Набір", "Клас", "Лунок", "Основний патерн до", "Основний патерн після", "З максимумом ДНК", "Залишок площі ядра, медіана", "Залишок площі клітини, медіана"].map(function (x, i) { return h("th", { class: i >= 2 ? "num" : null, text: x }); }))),
        h("tbody", null, rows))),
      h("p", { class: "muted small", style: { "margin-top": ".45rem" }, text: "У базовому LINCS поправка на густину зменшує не лише клас E (29/75 → 2/75), а й C (12/12 → 6/12, медіанний залишок площі клітини −0,2 %), тоді як B зростає з 1/15 до 4/15; у JUMP клас C зберігає 15/15 (+44,7 %)." }),
      srcLine("bonus/extended_v4.json"));
  }

  function v4QcAndNextExpCard(b) {
    var tv = b.extended_v4.two_tier_verdict;
    return card("Вилучені джерела і вирішальний експеримент", null,
      h("div", { class: "callout bad", style: { "margin-bottom": ".6rem" } },
        h("b", { text: "Вилучено відкликані статті: " }),
        h("span", { text: "жоден позитивний висновок на них не спирається. " }), h("span", { class: "srcs small", lang: "en", text: tv.retracted_excluded.join("; ") })),
      h("p", { class: "callout", text: plain(tv.discriminating_experiment_uk) }));
  }

  // ---- bonus shell ----
  function boSections(b) {
    var ok = b.integrity.state === "ok" && b.joint;
    var ids = ["summary", "experiment"];
    if (ok) ids.push("joint", "compounds", "args", "cvd", "robust");
    else if (b.decision && b.decision.length) ids.push("args");
    ids.push("limits");
    return BO_SECTIONS.filter(function (x) { return ids.indexOf(x.id) >= 0; });
  }
  function renderBonus(root) {
    var b = D.bonus;
    root.appendChild(viewHead("bonus", "Бонус · сполука X на MDA-MB-231",
      "Окремий експеримент: 19 ознак, три EC, 11 контролів. Відбір ознак 4T1, RMS і поріг 0,8 до X не застосовуються. Висновок про механізм — попередній і спирається на збіг із референсами."));
    if (b.status === "absent") { root.appendChild(empty("Бонусного блоку немає", "У запуску немає бонусного етапу. Розбір X ще не передано — показ продовжується без нього.")); return; }
    var sections = boSections(b);
    var st = state.bo;
    if (!sections.some(function (x) { return x.id === st.section; })) st.section = "summary";
    var onSummary = st.section === "summary";
    // without an assessment the status panel carries the only message of the page: it stays on top
    var panelFirst = onSummary && !b.assessment;
    var nav = h("nav", { class: "subnav", "aria-label": "Розділи бонусу" }, seg("Розділ бонусу", sections.map(function (x) { return { value: x.id, label: x.title }; }), st.section, function (v) { st.section = v; render(); }, { id: "bo-nav" }));
    var col = h("div", { class: "bo-main" });
    root.appendChild(h("div", { class: "bo-layout" }, nav, col));
    if (panelFirst) { col.appendChild(statusPanel(b)); col.appendChild(spacer()); }
    else col.appendChild(statusStrip(b));
    if (onSummary) append(col, bonusHero(b));
    var body = h("div", { class: "bo-body", id: "bo-" + st.section });
    col.appendChild(body);
    var draw = { summary: renderSummary, experiment: renderExperiment, joint: renderJoint, compounds: renderCompounds, args: renderArgs, cvd: renderCvd, robust: renderRobust, limits: renderLimits }[st.section];
    draw(body, b);
    if (onSummary && b.assessment) root.appendChild(limit("Лунки одного планшета, дози й сполуки залежні, тому частка не є ймовірністю класу." + (b.status === "complete" ? "" : " Етап неповний, висновок попередній.")));
  }

  // ------------------------------------------------------------------ shell
  var NARROW = ["compare", "challenge", "validation"];
  var renderers = { overview: renderOverview, explorer: renderExplorer, compare: renderCompare, challenge: renderChallenge, validation: renderValidation, bonus: renderBonus };
  function renderTabs() {
    var nav = document.getElementById("tabs");
    nav.textContent = "";
    VIEWS.forEach(function (v, i) {
      var sel = state.view === v.id;
      var b = h("button", {
        type: "button", class: "tab", role: "tab", id: "tab-" + v.id, "aria-selected": sel ? "true" : "false",
        "aria-controls": "main", tabindex: sel ? "0" : "-1", onclick: function () { go(v.id); }
      }, h("span", { class: "k", "aria-hidden": "true", text: String(i + 1) }), v.title);
      nav.appendChild(b);
    });
  }
  // the whole selection lives in the address: #view/part/part, so a link reopens the same picture
  function hashOf() {
    var st = state, p = [st.view];
    if (st.view === "overview") p.push(st.ov.well);
    else if (st.view === "explorer") p.push(st.ex.compound, st.ex.ec, st.ex.channel);
    else if (st.view === "compare") p.push(st.cmp.a, st.cmp.b, st.cmp.ec, "k" + st.cmp.k);
    else if (st.view === "challenge") p.push(String(st.ch.card));
    else if (st.view === "validation") p.push(st.val.omit, st.val.scale);
    else if (st.view === "bonus") p.push(st.bo.section);
    return "#" + p.join("/");
  }
  function oneOf(v, list, fallback) { return list.indexOf(v) >= 0 ? v : fallback; }
  function applyHash(hash) {
    var p = String(hash || "").replace(/^#/, "").split("/");
    if (!renderers[p[0]]) return false;
    var st = state, ids = compounds.map(function (c) { return c.id; });
    st.view = p[0];
    if (p[0] === "overview") st.ov.well = oneOf(p[1], D.plate.wells.map(function (w) { return w.well; }), st.ov.well);
    else if (p[0] === "explorer") {
      st.ex.compound = oneOf(p[1], ids, st.ex.compound);
      st.ex.ec = oneOf(p[2], ECS, st.ex.ec);
      st.ex.channel = oneOf(p[3], ["all"].concat(CHANNELS.map(function (c) { return c.id; })), st.ex.channel);
    } else if (p[0] === "compare") {
      var a = oneOf(p[1], ids, st.cmp.a), b = oneOf(p[2], ids, st.cmp.b);
      if (a !== b) { st.cmp.a = a; st.cmp.b = b; }
      st.cmp.ec = oneOf(p[3], ECS, st.cmp.ec);
      st.cmp.k = oneOf(Number(String(p[4] || "").replace("k", "")), [5, 10], st.cmp.k);
    } else if (p[0] === "challenge") {
      var n = Number(p[1]);
      if (D.challenge && D.challenge.cards.some(function (c) { return c.n === n; })) st.ch.card = n;
    } else if (p[0] === "validation") {
      st.val.omit = oneOf(p[1], ["none"].concat(OMITS), st.val.omit);
      st.val.scale = oneOf(p[2], ["lin", "sqrt"], st.val.scale);
    } else if (p[0] === "bonus") st.bo.section = oneOf(p[1], BO_SECTIONS.map(function (x) { return x.id; }), st.bo.section);
    return true;
  }
  function syncHash() {
    var want = hashOf();
    if (location.hash === want) return;
    // file:// pages may refuse history updates (SecurityError): navigation must not depend on it
    try { history.replaceState(null, "", want); } catch (err) {
      try { location.hash = want; } catch (err2) { /* stay on the in-memory view */ }
    }
  }
  function render() {
    var main = document.getElementById("main");
    var scroll = window.scrollY;
    main.textContent = "";
    main.setAttribute("aria-labelledby", "tab-" + state.view);
    var view = h("div", { class: "view" + (NARROW.indexOf(state.view) >= 0 ? " narrow" : "") });
    main.appendChild(view);
    renderers[state.view](view);
    renderTabs();
    syncHash();
    window.scrollTo(0, scroll);
  }
  function go(id, focusTab) {
    if (!renderers[id]) return;
    var changed = state.view !== id;
    state.view = id;
    render();
    if (changed) window.scrollTo(0, 0);
    if (focusTab) focusSel("#tab-" + id);
  }
  function isTyping(t) { return t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable); }
  function toggleFull() {
    if (document.fullscreenElement) document.exitFullscreen();
    else if (document.documentElement.requestFullscreen) document.documentElement.requestFullscreen().catch(function () { toast("Повний екран недоступний"); });
  }
  function init() {
    var banner = document.getElementById("mode-banner");
    if (D.meta.mode === "synthetic") {
      banner.textContent = "СИНТЕТИЧНІ ДАНІ · вигадані значення для перевірки інтерфейсу · не для захисту";
      banner.hidden = false;
    }
    var ri = document.getElementById("run-info");
    ri.textContent = "";
    ri.appendChild(document.createTextNode((D.meta.mode === "synthetic" ? "Синтетичні дані" : "Реальні дані") + " · значення з таблиць одного запуску. "));
    ri.appendChild(h("span", { class: "srcs mono", lang: "en", text: "outputs/" + D.meta.run_id + "/{main, analysis, bonus}" }));
    append(document.getElementById("btn-full"), icon("full_screen"));
    document.getElementById("btn-full").addEventListener("click", toggleFull);
    var dlg = document.getElementById("help");
    document.getElementById("btn-help").addEventListener("click", function () { dlg.showModal(); });
    document.getElementById("tabs").addEventListener("keydown", function (e) {
      var i = VIEWS.findIndex(function (v) { return v.id === state.view; });
      if (e.key === "ArrowRight") { e.preventDefault(); go(VIEWS[(i + 1) % VIEWS.length].id, true); }
      if (e.key === "ArrowLeft") { e.preventDefault(); go(VIEWS[(i - 1 + VIEWS.length) % VIEWS.length].id, true); }
      if (e.key === "Home") { e.preventDefault(); go(VIEWS[0].id, true); }
      if (e.key === "End") { e.preventDefault(); go(VIEWS[VIEWS.length - 1].id, true); }
    });
    document.addEventListener("keydown", function (e) {
      if (e.ctrlKey || e.metaKey || e.altKey || isTyping(e.target) || dlg.open) return;
      if (/^[1-6]$/.test(e.key)) { e.preventDefault(); go(VIEWS[Number(e.key) - 1].id); }
      else if (e.key === "f" || e.key === "F" || e.key === "а" || e.key === "А") { e.preventDefault(); toggleFull(); }
      else if (e.key === "?") { e.preventDefault(); dlg.showModal(); }
    });
    window.addEventListener("hashchange", function () {
      if (location.hash === hashOf()) return;
      var before = state.view;
      if (applyHash(location.hash)) { render(); if (before !== state.view) window.scrollTo(0, 0); }
    });
    if (D.challenge) state.ch.card = D.challenge.cards[0].n;
    applyHash(location.hash);
    render();
  }
  window.addEventListener("error", function (e) {
    var b = document.getElementById("mode-banner");
    if (b) { b.hidden = false; b.className = "mode-banner"; b.textContent = "Помилка інтерфейсу: " + (e.message || "невідома") + ". Резерв — статичні рисунки analysis/figures/."; }
  });
  init();
})();
