// DOM walk-through of a built demo page in jsdom (no network, no server).
// Usage: node frontend/tests/dom.test.mjs <index.html> [full|no-bonus|incomplete|no-analysis|no-joint|withheld|no-review]
import { readFileSync } from "node:fs";
import { TextDecoder } from "node:util";
import { JSDOM, VirtualConsole } from "jsdom";

const [file, variant = "full"] = process.argv.slice(2);
const html = readFileSync(file, "utf-8");
const errors = [];
const requests = [];
const vc = new VirtualConsole();
vc.on("jsdomError", (e) => errors.push(String(e && (e.message || e)).split("\n")[0]));
vc.on("error", (e) => errors.push("console.error " + e));

class NoNetwork {
  constructor() { requests.push("resource"); }
}
const dom = new JSDOM(html, {
  runScripts: "dangerously",
  pretendToBeVisual: true,
  url: "file:///offline/demo/index.html",
  virtualConsole: vc,
  beforeParse(w) {
    w.TextDecoder = TextDecoder;
    w.scrollTo = () => {};
    w.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
    w.HTMLDialogElement.prototype.close = function () { this.open = false; };
    w.URL.createObjectURL = () => "blob:offline";
    w.URL.revokeObjectURL = () => {};
    w.fetch = () => { requests.push("fetch"); return Promise.reject(new Error("offline")); };
    w.XMLHttpRequest = NoNetwork;
    w.addEventListener("error", (e) => errors.push("window.onerror " + e.message));
  },
});
const w = dom.window;
const d = w.document;
let checks = 0;
function ok(cond, msg) {
  checks++;
  if (!cond) { console.error("FAIL: " + msg); process.exitCode = 1; throw new Error(msg); }
}
const $ = (sel, root = d) => root.querySelector(sel);
const $$ = (sel, root = d) => Array.from(root.querySelectorAll(sel));
const main = () => d.getElementById("main");
const text = () => main().textContent;
function key(k, target = d.body) {
  target.dispatchEvent(new w.KeyboardEvent("keydown", { key: k, bubbles: true }));
}
function click(el) { el.dispatchEvent(new w.MouseEvent("click", { bubbles: true })); }
function byText(sel, t, root = d) { return $$(sel, root).find((e) => e.textContent.trim() === t); }
function radio(group, label) {
  const g = $(`[aria-label="${group}"]`);
  ok(g, "radiogroup " + group);
  const b = byText("button", label, g);
  ok(b, `option ${label} in ${group}`);
  return b;
}
const data = JSON.parse(d.getElementById("enamine-data").textContent);

try {
  // ---------- shell
  ok(errors.length === 0, "no errors at start: " + errors.join("; "));
  ok($("#mode-banner").textContent.includes("СИНТЕТИЧНІ ДАНІ"), "synthetic banner");
  ok(!$("#mode-banner").hidden, "banner visible");
  ok($$(".tab").length === 6, "six tabs");

  // ---------- overview
  ok($$(".well-g").length === 52, "52 active wells");
  ok($$(".well-empty").length === 16 * 24 - 52, "332 empty positions");
  const o02 = $('.well-g[data-well="O02"]');
  ok(o02, "O02 drawn");
  ok(!$$(".well-g").some((g) => g.dataset.well.startsWith("K")), "no K wells");
  click($('.well-g[data-well="B03"]'));
  ok(text().includes("Лунка B03") && text().includes("DMSO"), "select B03 shows DMSO");
  key("ArrowDown", $('.well-g[data-well="B03"]'));
  ok(text().includes("Лунка C03"), "ArrowDown moves to C03");
  click($('.well-g[data-well="O02"]'));
  ok(text().includes("Лунка O02") && text().includes("Cmpd 2 · EC20"), "O02 is Cmpd 2 EC20");
  ok(text().includes("Ряд O замість K"), "O-row note");
  ok($$("tbody tr", main()).length >= 13, "condition table");
  if (variant !== "no-analysis") {
    ok($$(".ans", main()).length >= 3, "answer cards open the overview");
    ok($("#scatter-card svg"), "RMS against nuclei scatter");
    ok(!$(".corr", main()), "the correlation matrix moved to tab 4");
    ok(/\d+(–\d+)? з 12/.test(text()) && !/\d+ · \d+ · \d+ з 12/.test(text()), "correct answers are written as one range of 12");
  }
  ok(!$(".run-chip") && !$(".eyebrow"), "run chip and eyebrow are gone from the page");
  ok($("#run-info") && $("#run-info").textContent.length > 0, "run information lives in the help dialog");

  // ---------- all views by keyboard
  for (const [k, title] of [["1", "4T1: що показав планшет"], ["2", "Профіль сполуки"], ["3", "Порівняння"], ["4", "Розрізнюваність"], ["5", "Порядок доз"], ["6", "Бонус"]]) {
    key(k);
    // the stability title is built from the data; without analysis it falls back to the plain name
    ok($("h1", main()).textContent.includes(title) || (k === "5" && $("h1", main()).textContent.includes("Стійкість")), `key ${k} opens ${title}`);
    ok($(`.tab[aria-selected="true"]`).textContent.includes(VIEW_TITLE(k)), "tab state " + k);
  }
  key("ArrowRight", $(".tab[aria-selected='true']"));
  ok($("h1", main()).textContent.includes("планшет"), "ArrowRight on tabs wraps to overview");
  key("?");
  ok($("#help").open, "help dialog opens with ?");
  $("#help").close();

  if (variant === "no-analysis") {
    for (const k of ["3", "4", "5"]) {
      key(k);
      ok($(".empty", main()), "empty state for view " + k);
    }
  } else {
    // ---------- explorer: three selection states + empty channel
    key("2");
    const states = [["Piperine", "EC20"], ["Cmpd 2", "EC90"], ["Cmpd 3", "EC50"]];
    for (const [c, e] of states) {
      click(radio("Сполука", c));
      click(radio("EC", e));
      ok($(".card h2", main()) && text().includes(c + " · " + e), `explorer heading ${c} ${e}`);
      ok($$(".cell-region").length === 5, "five schematic regions");
      ok(text().includes("Схема · не мікрофотографія"), "schematic label");
    }
    click(radio("Канал", "ER"));
    ok(text().includes("У каналі немає відібраних ознак"), "empty channel state for wv2");
    ok($$(".na", main()).length > 0, "NA marks shown for empty channel");
    click($('.cell-region[data-ch="wv1"]'));
    ok($('.cell-region[data-ch="wv1"]').getAttribute("aria-pressed") === "true", "schematic click selects wv1");
    ok(text().includes("Провідні ознаки · DNA"), "drivers filtered by the DNA channel");

    // ---------- compare: swap keeps the pair row
    key("3");
    const metrics = () => $$(".kpi .v", main()).map((e) => e.textContent).join("|");
    const rowLabel = () => $$(".src", main()).map((e) => e.textContent).find((t) => t.includes("overlap.csv"));
    const before = metrics();
    const beforeRow = rowLabel();
    click(byText("button", "Поміняти", main()));
    ok(metrics() === before, "swap keeps metrics");
    ok(beforeRow && rowLabel() === beforeRow, "swap keeps overlap row (source line)");
    ok(radio("Сполука A", "Cmpd 1").getAttribute("aria-checked") === "true", "A became Cmpd 1");
    ok(radio("Сполука B", "Cmpd 1").disabled, "same compound disabled on B side");
    ok(radio("Сполука A", "Piperine").disabled, "A cannot equal B (Piperine)");
    click(radio("Сполука B", "Cmpd 3"));
    click(radio("Сполука A", "Piperine"));
    ok(radio("Сполука A", "Piperine").getAttribute("aria-checked") === "true", "A set to Piperine");
    click(radio("EC", "EC20"));
    click(radio("K провідних", "K = 5"));
    ok(text().includes("Перетин порожній"), "empty intersection explained");
    const sign = $$(".kpi", main()).find((k) => k.textContent.includes("Однаковий знак"));
    ok(sign && $(".na", sign), "NA shown instead of zero for sign agreement");

    // ---------- distinguishability: the answer is on the page without a click
    key("4");
    ok(text().includes("Розрізнюваність"), "tab 4 is named by its question");
    ok($$(".tally .kpi").length === 3, "tally per method is visible at once");
    const outRows = $$(".outcome-grid tbody tr");
    ok(outRows.length === 12, "12 held-out cases");
    ok(outRows.every((r) => $$(".badge", r).length === 3), "3 outcomes per case");
    ok($$(".outcome-grid .b-wrong").length > 0, "errors shown");
    ok(!byText("button", "Показати результат", main()), "no reveal step");
    ok($$(".corr td, .corr rect", main()).length >= 144, "12 x 12 correlation matrix lives here");
    ok(text().includes("Що видно найбільше") && text().includes("Чого матриця не передає"), "two notes under the matrix");
    ok(text().includes("Пірсон"), "the coefficient is named");
    ok($("details.casebox"), "one case is a collapsible block");
    click(outRows[4]);
    ok($("details.casebox").open && $$(".method").length === 3, "a row opens three forecasts of the case");
    ok($$(".method").every((m) => $$(".scorebars .track", m).length === 4), "four scores per method");

    // ---------- validation: four controls + summary
    key("5");
    for (const opt of ["Без B02", "Без B03", "Без B04", "Без B05", "Усі 4 DMSO"]) {
      click(radio("Варіант контролю", opt));
      ok(radio("Варіант контролю", opt).getAttribute("aria-checked") === "true", "control toggle " + opt);
      if (opt === "Без B03") ok(text().includes("немає · нульова SD контролю"), "the reason of an empty row is written in words without B03");
    }
    ok($$(".sens-row", main()).length === 12, "12 conditions in sensitivity view");
    ok($("h1", main()).textContent.includes("Порядок доз"), "dose order summary in the title");
    ok($$(".sens-key .omark").length >= 4, "every omitted well has its own mark in the legend");
    click(radio("Шкала осі", "Стиснута (√)"));
    ok(w.location.hash.endsWith("/sqrt"), "axis scale is kept in the address");
  }

  // ---------- bonus states
  key("6");
  if (variant === "no-bonus" || variant === "no-analysis") {
    ok($("h1", main()).textContent.includes("Бонус"), "bonus view opens");
    ok(text().includes("Бонусного блоку немає"), "absent bonus message");
    ok(!$(".subnav") && !$(".tile"), "no sections or status tiles without a bonus stage");
  } else bonusWalk();

  function sections() { return $$(".subnav button").map((b) => b.textContent.trim()); }
  function section(label) {
    const b = byText(".subnav button", label);
    ok(b, "bonus section " + label);
    click(b);
    ok($(".subnav button[aria-checked='true']").textContent.trim() === label, "section selected: " + label);
    ok($(".bo-body"), "section body drawn: " + label);
    return $(".bo-body");
  }
  function shares(root) { return $$(".share .n", root).map((e) => e.textContent.trim()); }
  function allShares(root, what) {
    const s = shares(root);
    ok(s.length > 0, "shares present in " + what);
    ok(s.every((x) => /^\d+\/\d+$/.test(x)), what + ": every share shows numerator and denominator: " + s.find((x) => !/^\d+\/\d+$/.test(x)));
  }

  function bonusWalk() {
    const b = data.bonus;
    const hypothesisShown = () => /Провідна гіпотеза —|Клас [A-E]/.test(text()) || !!$(".b-stance-leading");
    if (variant === "no-joint") {
      ok(b.integrity.state === "legacy", "v1 run: legacy integrity");
      ok(text().includes("старий формат v1"), "v1 note instead of the assessment");
      ok(!$(".tile"), "no assessment tiles for a v1 run");
      ok(sections().join("|") === "Підсумок|Експеримент X|За і проти|Обмеження і метод", "v1 sections: " + sections().join("|"));
      ok($$(".verdict").length === 5, "v1 verdict cards kept");
      section("Експеримент X");
      ok($$(".x-heat .hcell-g").length === 57, "57 bonus cells (v1)");
      return;
    }
    if (variant === "withheld") {
      ok(b.integrity.state === "failed", "tampered run flagged failed");
      ok(text().includes("Верифікацію не пройдено"), "failure explained");
      ok(!b.assessment && !b.joint && !b.decision.length && !b.moa, "no verdict data in the payload");
      ok(sections().join("|") === "Підсумок|Експеримент X|Обмеження і метод", "only data sections: " + sections().join("|"));
      ok(!hypothesisShown() && !$(".verdict") && !$(".tile"), "no hypothesis anywhere on the page");
      ok(!text().includes("Провідна гіпотеза"), "no leading hypothesis words");
      section("Експеримент X");
      ok($$(".x-heat .hcell-g").length === 57 && $$(".bo-map .well-g").length === 20, "measured X data still shown");
      section("Обмеження і метод");
      ok(!hypothesisShown(), "no hypothesis in limits");
      return;
    }
    if (variant === "partial") {
      ok(b.assessment && b.assessment.joint_analysis === "absent" && !b.joint, "partial references: no joint tables");
      ok(sections().join("|") === "Підсумок|Експеримент X|Обмеження і метод", "partial sections: " + sections().join("|"));
      ok(!$(".tile"), "the stage checklist is not repeated on the summary");
      section("Обмеження і метод");
      ok($$(".tile").length === 10 && text().includes("не виконано"), "status tiles say the joint analysis was not run");
      const comparison = $$(".tile").find((tile) => tile.textContent.includes("Порівняння з референсами"));
      ok(comparison && comparison.querySelector(".v").textContent === "немає"
        && comparison.textContent.includes("немає обчислених знаків змін"), "no usable reference signs in the comparison tile");
      section("Підсумок");
      ok(text().includes("Гіпотезу не визначено"), "no hypothesis defined");
      ok(!$(".matrix") && !$(".b-stance-leading"), "no class grid without joint tables");
      section("Обмеження і метод");
      ok(text().includes("Референси неповні"), "references incomplete limitation");
      return;
    }
    if (variant === "no-review") {
      ok(b.integrity.state === "ok" && b.assessment.leading_hypothesis === null, "review withheld, tables fine");
      ok(text().includes("не підтверджена") && text().includes("Гіпотезу не показано"), "withheld review explained");
      ok(!$(".b-stance-leading") && !text().includes("Провідна гіпотеза —"), "no class named");
      ok(text().includes("етап: неповний"), "incomplete status visible");
      section("Обмеження і метод");
      ok($$(".tile").length === 10, "tiles still shown");
      section("Спільний патерн");
      allShares($(".bo-body"), "joint matrix (no review)");
      section("Лідер проти альтернативи");
      ok(text().includes("Немає пари лідер"), "no leader/alternative pair message");
      section("За і проти");
      ok(text().includes("Позиції експерта немає"), "no expert stance in args");
      return;
    }
    // ---- full and incomplete
    const expected = variant === "incomplete" ? "неповний" : "повний";
    ok(text().includes("етап: " + expected), "status badge " + expected);
    ok(!$(".tile"), "the stage checklist is not repeated on the summary");
    section("Обмеження і метод");
    ok($$(".tile").length === 10, "ten status tiles");
    const tiles = $$(".tile").map((t) => t.textContent);
    ok(tiles.some((t) => t.includes("Провідна гіпотеза") && t.includes("Клас A")), "leading class tile");
    ok(tiles.some((t) => t.includes("Впевненість") && t.includes("низька")), "confidence tile");
    ok(tiles.some((t) => t.includes("Головна альтернатива") && t.includes("Клас B")), "alternative tile");
    ok(tiles.some((t) => t.includes("Формально відхилено") && t.includes(b.assessment.formally_rejected + " з 4")), "formally rejected tile");
    if (variant === "incomplete") ok(text().includes("Чому етап неповний"), "incomplete state explained");
    ok(sections().length === 8, "eight sections: " + sections().join("|"));
    ok(!text().includes("0,8 ") || text().includes("поріг 0,8 до"), "no 0.8 threshold applied to X");

    // summary: five classes, every share n/N, never a probability
    let body = section("Підсумок");
    ok($$(".matrix tbody tr", body).length === 5, "five class rows");
    allShares(body, "summary");
    ok(text().includes("Це частота збігу, а не ймовірність класу"), "frequency is not a probability");
    ok($(".callout.warn", body) && /режим числа клітин/.test($(".callout.warn", body).textContent), "count regime limit on the summary");
    ok($$(".matrix tr.is-lead", body).length === 1, "leading class row marked");

    // experiment: map, counts, directions, profile, detail
    body = section("Експеримент X");
    ok($$(".bo-map .well-g").length === 20, "20 wells in the H14-L17 map");
    click($(".bo-map .well-g[data-well='I15']"));
    ok(text().includes("X EC80, повтор 1 з 3"), "map well detail");
    ok($$(".cbar").length === 4, "four count bars");
    ok($$(".x-heat .hcell-g").length === 57, "57 bonus cells");
    ok($$(".dirbar").length === 5, "five key directions");
    click(radio("EC", "EC20"));
    ok($$(".dirbar").length === 5, "directions at EC20");
    click(radio("Показник", "% зміни"));
    ok(radio("Показник", "% зміни").getAttribute("aria-checked") === "true", "percent scale selected");
    click($$(".x-heat .hcell-g")[0]);
    ok(text().includes("Повтори I · J · K") && text().includes("Проти діапазону DMSO"), "bonus cell detail with effects");
    ok($$(".x-heat .na, .x-heat .hcell-g").length >= 57, "heat drawn after toggle");

    // joint: edge rule, unit, cut-off, sigma
    body = section("Спільний патерн");
    allShares(body, "joint wells");
    const rows0 = $$(".matrix.wide tbody tr:not(.grouprow)", body).length;
    ok(rows0 >= 4, "pattern variants listed: " + rows0);
    const names = $$(".pname", body).map((e) => e.textContent);
    ok(names.some((n) => n.includes("Основний патерн")) && names.some((n) => n.includes("SD")) && names.some((n) => n.includes("Поза діапазоном")), "variants: primary, SD thresholds, outside DMSO range");
    click(radio("Правило краю", "не застосовано"));
    allShares($(".bo-body"), "joint without edge rule");
    click(radio("Колонка Σ (обидва джерела разом)", "показати"));
    ok($$(".matrix.wide thead th.sub").some((e) => e.textContent === "Σ"), "sigma column shown on request");
    click(radio("Одиниця", "сполуки"));
    allShares($(".bo-body"), "joint compounds");
    for (const c of ["1/2", "2/3", "3/4"]) { click(radio("Поріг правила", c)); allShares($(".bo-body"), "joint cut-off " + c); }
    ok($$(".card h2").some((h) => h.textContent.includes("Підгрупи")), "subgroup card");
    click(radio("Варіант", "+ максимум ДНК"));
    allShares($(".bo-body"), "subgroups with max DNA");

    // compounds and doses
    body = section("Сполуки і дози");
    ok($$("table.comp tbody tr", body).length > 0, "compound rows");
    for (const c of ["1/2", "2/3", "3/4"]) {
      click(radio("Поріг", c));
      ok($$("table.comp th").some((th) => th.textContent === "Проходить " + c), "compound table follows cut-off " + c);
      allShares($(".bo-body"), "cut-off matrix " + c);
    }
    click(radio("Клас", "A"));
    ok($$("table.comp tbody tr").every((r) => r.children[0].textContent === "A"), "class filter A");
    ok($$("table.comp tbody tr").every((r) => /^\d+\/\d+$/.test(r.children[4].textContent) && /^\d+\/\d+$/.test(r.children[5].textContent)), "wells and doses as n/N");
    click(radio("Правило краю", "не застосовано"));
    ok($$("table.comp tbody tr").length > 0, "compounds without edge rule");
    click(radio("Варіант патерну", "+ максимум ДНК"));
    ok($$("table.comp tbody tr").length > 0, "compounds for with_max");

    // arguments
    body = section("За і проти");
    ok($(".b-stance-leading", body), "leading class opens first with its stance");
    for (const c of ["A", "B", "C", "D", "E"]) {
      const g = $("[aria-label='Клас']");
      const btn = $$("button", g).find((x) => x.textContent.trim().startsWith(c + " ·"));
      ok(btn, "class selector " + c);
      click(btn);
      ok($(".reason", $(".bo-body")), "expert reason for " + c);
    }
    ok($$("details summary").some((s) => s.textContent.includes("Усі рядки класу")), "all evidence rows on demand");

    // leader versus alternative
    body = section("Лідер проти альтернативи");
    ok($("table.cvd", body) && $$("table.cvd thead th", body).length === 3, "two classes side by side");
    ok(/Клас A/.test($("table.cvd thead", body).textContent) && /Клас B/.test($("table.cvd thead", body).textContent), "leader A versus alternative B");
    allShares(body, "leader vs alternative");

    // robustness
    body = section("Стійкість");
    ok(text().includes("Виключення однієї сполуки класу"), "leave-one-out card");
    allShares(body, "robustness");
    for (const c of ["A", "B", "C", "D", "E"]) {
      click(radio("Клас", c));
      allShares($(".bo-body"), "leave-one-out " + c);
    }
    ok(text().includes("Вікно числа клітин") && text().includes("Без правила краю"), "count window and no-edge cards");
    click(radio("Лунки", "вікно 60–110 %"));
    click(radio("Масштаб, п.п.", "25"));
    ok(text().includes("Перевірка за розміром змін"), "magnitude check");
    ok($(".na", $(".bo-body")) || $$("td", $(".bo-body")).some((td) => td.textContent.includes("немає кандидатів")), "classes without candidates in the window say so (not zero)");
    ok(text().includes("Чи розрізняють ці знаки відомі сполуки"), "discrimination card");
    ok(text().includes(b.assessment.discrimination.correct + " з " + b.assessment.discrimination.of), "discrimination counts shown");

    // limits and method
    body = section("Обмеження і метод");
    ok(!text().includes("при EC80; його немає"), "zero rejected classes does not imply zero conflicts");
    ok($$(".limits li", body).length >= 6, "limitations listed");
    ok(text().includes("Режим числа клітин") && text().includes("Залежні спостереження") && text().includes("Різні клітинні лінії"), "required limitations");
    ok(text().includes("Мало референсних сполук"), "few compounds limitation");
    ok($$("table", body).length >= 1 && text().includes("контрольні суми з маніфесту"), "regime table and file hashes");

    // keyboard: arrows move across sections
    const nav = $("[aria-label='Розділ бонусу']");
    key("ArrowLeft", $(".subnav button[aria-checked='true']"));
    ok($(".subnav button[aria-checked='true']").textContent.trim() === "Стійкість", "ArrowLeft moves to the previous section");
    ok(nav, "section radiogroup labelled");
    ok(hypothesisShown(), "hypothesis shown in the verified run");
  }

  ok(errors.length === 0, "no JS errors: " + errors.join("; "));
  ok(requests.length === 0, "no network requests: " + requests.join(","));
  console.log(`dom ok · ${variant} · ${checks} checks`);
} catch (e) {
  if (!process.exitCode) { console.error(e); process.exitCode = 1; }
  if (errors.length) console.error("JS errors:", errors.join("\n"));
}

function VIEW_TITLE(k) {
  return ["Огляд", "Профіль сполуки", "Порівняння", "Розрізнюваність", "Стійкість", "Бонус X"][Number(k) - 1];
}
