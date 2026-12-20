# Bonus X · літературний огляд за класами A–E

Дата: 2026-12-19. Автор: біологічний аналітик (субагент). Значення вимірювань X до запитів і пошуку не потрапляли; читалися лише загальний фенотип із брифу, `docs/biology/*.md`, `references/compounds.csv`, `references/measurements.csv`, текст завдання та `Bonus-X.md`.

## 0. Як читати позначки

| Позначка | Значення |
|---|---|
| **[Ф]** | Факт, перевірений мною в цій сесії (джерело — номер Rn нижче). |
| **[І]** | Інтерпретація: логічний висновок із фактів, не вимірювання. |
| **[С]** | Спекуляція: правдоподібно, але перевірити нема чим. |
| **UNVERIFIED** | Твердження не вдалося перевірити. Використовувати не можна без перевірки. |
| ✔п / ✔а / ◐ | У списку літератури: ✔п — відкрито сторінку/повний текст; ✔а — прочитано анотацію (Crossref / Europe PMC / PubMed); ◐ — підтверджено лише бібліографічний запис (назва, журнал, рік, DOI), зміст не читався. |

Що НЕ вдалося відкрити: повний текст Sutherland 2011 (AACR, HTTP 403), nature.com напряму (редирект на cookie-шлюз; ті самі статті читалися через PMC), bioRxiv лише частково (перші ~200 тис. із ~299 тис. символів).

## 1. Ключове: середня яскравість на ядро ≠ вміст ДНК

- **[Ф]** CellProfiler: `MeanIntensity` — середня яскравість пікселів усередині об'єкта; `IntegratedIntensity` — сума яскравостей пікселів; `Area` — кількість пікселів об'єкта (R62). Отже, для одного й того самого набору пікселів `Mean = Integrated / Area`.
- **[І]** Ядро стало більшим за тієї самої суми сигналу → середня яскравість падає без втрати ДНК. І навпаки, вміст ДНК міг зрости (4N), а середня яскравість залишитися попередньою або впасти. Саме «mean» не розрізняє «більше ДНК», «більша площа за тієї самої ДНК» і «менш компактний хроматин».
- **[Ф]** Для стадіювання клітинного циклу за зображеннями використовується сумарна (інтегральна) яскравість ДНК і площа ядра, а не середня (R54, ◐: лише назва протоколу; зміст не читався — **UNVERIFIED** у деталях).
- **[І]** У 19 ознаках X є лише середня та максимальна яскравість ДНК і площа ядра (`references/measurements.csv`, `docs/biology/feature_guide.md`). Сумарної яскравості немає. Вміст ДНК за ними не визначити. Окремі оцінки «площа × середнє ≈ const» (у `Bonus-X.md` ядро +8,9 %, mean −7,7 % на EC80) дають лише грубу підказку: добуток двох середніх по лунці не дорівнює середньому по ядрах добутку (коваріація, неоднорідність популяції), і в самому репозиторії це застережено.
- **[І]** Якби збільшення ядер пояснювалося накопиченням 4N-клітин, сумарна яскравість мала б зростати; приблизно стале «площа × mean» радше узгоджується з набуханням/розпластуванням ядра за незмінного вмісту ДНК (у тому числі в G1-арештованих «старих» клітин), ніж із масовим G2/4N-арештом. Це аргумент проти **сильної** версії «G2/поліплоїдія» для будь-якого класу, але слабкий: можлива частка клітин із 4N, замаскована падінням mean із порогових і сегментаційних причин. Перевірка — сумарна яскравість ДНК/проточна цитометрія (розділ 8).

## 2. Клас A — антимітотичні агенти (динаміка мікротрубочок)

**Підгрупи.** Стабілізатори (паклітаксел, доцетаксел) і дестабілізатори (нокодазол, колхіцин, вінбластин). Анотація Drug Repurposing Hub «tubulin polymerization inhibitor» для таксанів вводить в оману щодо напряму: таксани посилюють полімеризацію (R18).

**Очікуваний фенотип (сублетальні дози).**
- **[Ф]** Паклітаксел у низьких концентраціях блокує мітоз на межі метафаза/анафаза; напівмаксимальні пригнічення проліферації та мітозу збігаються (≈8 нМ, HeLa), а маса полімеру мікротрубочок зростає лише за субмікромолярних доз — тобто на рівні пригнічення поділу діє кінетична стабілізація, а не зміна маси (R18, ✔а).
- **[Ф]** Наномолярний нокодазол блокує клітини в мітозі без сумарного розбирання мікротрубочок, змінюючи динамічну нестабільність (R20, ✔а).
- **[Ф]** Наслідок тривалої обробки неоднорідний: загибель у мітозі, «прослизання» (вихід із мітозу без поділу) тощо; профіль залежить від лінії (15 ліній, >10 000 клітин, R21, ✔а). Прослизання відбувається через поступову деградацію цикліну B за активного чекпойнту (R22, ✔а).
- **[І]** Після прослизання — великі клітини з одним збільшеним або кількома ядрами (4N, G1-тетраплоїд). Це пояснює, чому антимітотики за сублетальної дози можуть давати «збільшені» клітини/ядра. У самій анотації R22 тетраплоїдію не названо — висновок мій.
- **[Ф]** У Cell Painting тубулін не забарвлюється (канали: ДНК, ER, RNA/ядерця, AGP, Mito; завдання, p.1–3). Утім, фінгерпринти тубулінових агентів у CP впізнавані й спільні для різних хемотипів (R17, ✔а); у панелі цитотоксикантів тубулінові отрути утворюють окремий кластер (R15, ✔п).
- **Дані брифу (мною не перераховувалися):** максимальна яскравість ДНК зростає в LINCS у A в 90 із 90 лунок — **[І]** узгоджується з конденсованим мітотичним хроматином, у X на EC80 вона трохи падає.

**Час і концентрації.** Плато втрати клітин за низьких доз: я порахував за публічним `cell_count` LINCS (A549, 48 год): паклітаксел і доцетаксел залишають ≈13–15 % клітин DMSO вже на 0,04 мкМ і на всіх дозах до 10 мкМ (пласка крива), колхіцин — 52 % на 0,04 мкМ і ~10–15 % вище (R63, [Ф] за власним розрахунком, див. `extra_references.md`). **[І]** Для антимітотиків «морфологічний ефект за майже збереженої кількості клітин» нетиповий на 48 год; на 24 год у MCF7 картина м'якша (розділ 6 `extra_references.md`).

## 3. Клас B — епігенетичні модулятори (інгібітори HDAC)

**Очікуваний фенотип.**
- **[Ф]** Інгібування HDAC пов'язують із деконденсацією хроматину (огляд R43, ✔п, частково). У HeLa бутират натрію та MS-275 за 48 год збільшували площу й об'єм ядра залежно від дози; автори пояснюють це декомпактизацією хроматину (R44, ✔п).
- **[Ф]** Вориностат змінював 3D-морфометрію ядра злоякісних клітин стравоходу (R46, ✔а); **напрям зміни розміру не підтверджено** (в анотації не вказано; у вторинному переказі вебпошуку було «зменшення» — **UNVERIFIED**).
- **[Ф]** Гіперацетилювання перед мітозом порушує конденсацію хромосом і сегрегацію, активує мітотичний чекпойнт (R45, ✔а; первинні фібробласти).
- **[І]** Деконденсація за тієї самої кількості ДНК → більше ядро та менша середня яскравість ДНК — це саме знак X. Тобто B теоретично правдоподібний і **не відкидається самим напрямом ознак**. Додатково: сильне падіння кількості клітин для HDACi не обов'язкове (у LINCS Batch 2 є 12 із 36 рядків «речовина × доза» MCF7 24 год і 15 із 36 на 48 год зі збереженням 60–110 % клітин, див. `extra_references.md`).
- **Дані брифу:** трійка в LINCS 1/15, у JUMP 1/13, середня яскравість ДНК у вориностату в референсах вища за DMSO. **[І]** Емпірика референсів суперечить «теоретичному» очікуванню; причина (панобіностат 28,9 % клітин у JUMP source_7 проти вориностату 75 % — різні режими токсичності, R66 за моїм розрахунком) не з'ясована. **UNVERIFIED:** яка саме з версій (A549/U2OS-специфічна відповідь vs. артефакт яскравості ДНК-барвника після ацетилювання) пояснює зростання mean.

## 4. Клас C — пошкодження ДНК (інгібітори топоізомераз)

**Механізм.** Камптотецин і топотекан — отрути Top1 (стабілізують розщеплювані комплекси, R25 ◐, R24 ◐); етопозид — отрута Top2 (hub target TOP2A/B, R60 ◐, `references/compounds.csv`). Тому підгрупа біологічно однорідна, на відміну від D.

**Очікуваний фенотип.**
- **[Ф]** Після пошкодження ДНК пухлинні клітини йдуть у G2-арешт; у RKO p53 дикого типу арештовується в G1 і G2, а клітини без функціонального p53 — лише в G2 (R26, ✔а, етопозид і камптотецин, IC90, 24 год).
- **[Ф]** Помірні дози доксорубіцину спричиняють «senescence-like phenotype» (морфологічні, ферментативні та плоїдні зміни) в 11 із 14 ліній солідних пухлин, включно з усіма лініями з p53 дикого типу та половиною ліній із мутантним p53; він не залежить від загибелі в мітозі (R28, ✔а). Огляд про старіння як результат терапії: R29 (✔а): старі клітини метаболічно активні.
- **[Ф]** DNA damage → старіння в клітинах із p53 дикого типу через p53/p21 (R27, ✔а) — **не** про p53-мутантні лінії на кшталт MDA-MB-231.
- **[Ф]** У SPACe етопозид (і AMG-900) змінює ядерний і ядерцевий компартменти (R12, ✔п).
- **[І]** Для p53-мутантної лінії логічно очікувати G2-арешт із великими ядрами та клітинами, і далі або загибель у мітозі, або ендоредуплікацію — це висновок із R26 і R28, прямого експерименту на MDA-MB-231 із топоізомеразними отрутами я не знайшов (пошук Europe PMC/WebSearch). **UNVERIFIED** для MDA-MB-231.
- **[Ф, за публічними даними]** У LINCS A549 48 год камптотецин залишає 7,5–12,7 % клітин DMSO на всіх дозах 0,04–10 мкМ; етопозид — 66→13 %; у JUMP source_7 (0,625 мкМ) етопозид 40,1–43,8 %, топотекан 37,8–41,1 % (розрахунок за `cell_counts` JUMP, R66; цифри з брифу 37,8–43,8 % підтверджено). У MCF7 за 48 год епірубіцин, мітоксантрон і камптотецин при 0,1 мкМ залишають 20–33 %, за 24 год — 56–74 % (R63, розрахунок). **[І]** У публічних даних звичайний режим C — виражена втрата клітин; режиму «86 %» для високоефективної отрути топоізомерази там немає.

**Концентрація/час.** Морфологія «старіння» потребує днів (**UNVERIFIED** щодо конкретних строків; в анотації R28 часу немає). Приріст втрати клітин між 24 і 48 год — різкий (див. вище). Час обробки X у завданні не вказано (перевірено за текстом PDF).

## 5. Клас D — мітотичні кінази (Aurora, PLK)

Усередині D два біологічно протилежні фенотипи, їх не можна усереднювати.

**PLK1 (BI-2536, воласертиб).**
- **[Ф]** BI 2536: затримка в профазі, потім прометафаза з монополярними веретенами, активований чекпойнт складання веретена та арешт (R35, ✔а). Мітотичний арешт → апоптоз; у пухлинах накопичення фосфо-гістону H3 та аберантні веретена (R36, ✔а).
- **[Ф]** BI-2536 також інгібує BRD4 (R39, ✔а; у hub target BRD4|PLK1|PLK2|PLK3) — позакласова епігенетична активність.
- **[І]** Округлі клітини з конденсованим хроматином: ядро не більше, а яскравіше; клітинна площа за сегментацією не зобов'язана зростати; втрата клітин швидка (у даних брифу PLK у JUMP 0/14 трійних, у LINCS «переважно PLK» — загалом 64/110).
- **[Ф, розрахунок R63/R66]** BI-2536 залишає 9,5–12 % клітин на всіх дозах A549 48 год, воласертиб 5,5–17 %.

**Aurora (алісертиб — A-селективний, барасертиб — B-селективні проліки, тозасертиб — pan-Aurora + інші кінази).**
- **[Ф]** VX-680 спричиняє накопичення ≥4N клітин; ендоредуплікація та апоптоз виражені в клітинах із порушеним p53-залежним постмітотичним чекпойнтом, обмежені в A549 та MCF-7 (p53 дикого типу) і відбуваються в U2OS та RKO; залежить від часу індукції p21 (R31, ✔а).
- **[Ф]** Інгібітор Aurora B AZD1152: тимчасове пригнічення фосфорилювання H3, потім 4N, потім >4N (R32, ✔а, in vivo).
- **[Ф]** Інгібітори Aurora A/B: старіння; MLN8054 — ріст ядра й тіла клітини, вакуолізація (R33, ✔а); пригнічення AURKB → тетраплоїдне старіння з неправильною формою ядер (R34, ✔а).
- **[І]** Для p53-мутантних MDA-MB-231 (розділ 7) очікується посилена поліплоїдизація за R31 — саме «великі ядра, великі клітини, мало загибелі в першу добу». Це **єдиний** підклас, у якого теоретично збігаються три ознаки X та обмежена втрата клітин. Прямого тесту на MDA-MB-231 немає (**UNVERIFIED**).
- **[Ф]** Профіль клітинних фенотипів 41 модулятора циклу показує неоднорідні, залежні від концентрації відповіді та слабкий зв'язок із потенцією in vitro на ферменті (R16, ✔а; повний текст недоступний, деталі «Aurora vs PLK» — **UNVERIFIED** на рівні статті).

**Розділення C і D за літературою.** Режим: C — G2-арешт/старіння без мітозу (низький pH3, високий γH2AX); PLK — мітотичний арешт (високий pH3); Aurora B — пригнічення pH3, потім 4N→>4N (R32, R26, R36). За 19 ознаками X жодної із цих відмінностей не видно (немає ані pH3, ані γH2AX, ані DNA content).

## 6. Клас E — інгібітори синтезу білка та mTOR

- **[Ф]** Інгібування mTOR рапаміцином зменшує розмір клітин; сигнали S6K1 та 4EBP1/eIF4E визначають розмір (R47, ✔а). Трансляційні інгібітори (циклогексимід R49 ✔а, еметин R50 ✔а — але еметин в анотації не названо, **UNVERIFIED** на рівні абстракту; HHT R51 ◐) блокують елонгацію/ініціацію.
- **[І]** Очікування: клітини не ростуть → менший або такий самий розмір, цитостаз (в A549 еверолімус/сиролімус зберігають ~45–80 % клітин), незначний розпад клітин. Це вступає в суперечність зі збільшенням клітинної та ядерної площі X.
- **Дані брифу:** еверолімус у LINCS дає трійку у 26/30 — **[Ф за брифом, не перераховано]**. Проти очікування з R47. Причина **не встановлена**; рапалоги неповно пригнічують 4E-BP1-залежну трансляцію (відображено в назві R53 ◐: «rapamycin-resistant functions of mTORC1»), але пояснення саме цього ефекту — **[С]**.
- **[Ф]** mTOR-інгібітори нового типу (AZD8055, торин-1) ATP-конкурентні (R52 ◐, R53 ◐) — це підтипи, що поводяться інакше, ніж рапалоги: у JUMP вони зберігають 74 % і 57 % клітин (R66, розрахунок, source_7).
- **Роль «кількості клітин»:** E — єдиний клас, де обмежена втрата клітин (~50–80 %) — норма; однак розмір клітин — протилежний.

## 7. Клітинні лінії: MDA-MB-231 проти A549 та U2OS (і MCF7)

| Властивість | MDA-MB-231 | A549 | U2OS | MCF-7 | Джерело |
|---|---|---|---|---|---|
| TP53 | p.Arg280Lys, гомозигота | мутацій не повідомлено | мутацій не повідомлено | мутацій не повідомлено | R57 [Ф] |
| Інші | CDKN2A/B делеція, KRAS G13D, BRAF G464V | KRAS G12S, STK11 Q37* | PPM1D R458* (гетерозигота) | PIK3CA E545K | R57 [Ф] |
| Час подвоєння | 24,7–41,9 год за різними джерелами (ATCC 38 год; DSMZ ~25–30 год; NCI 41,9 год) | 18–37 год (22–27 год в основних посиланнях) | ~25–36 год | 24–80 год (25 год NCI) | R57 [Ф] |

- **[Ф]** Твердження брифу «≈24–30 год» — нижня межа діапазону; за ATCC/NCI подвоєння 38–42 год (R57).
- **[Ф]** Ефект лінії на морфологію: у SPACe сім ліній, серед яких MDA-MB-231; більшість хімікатів дають лінія- та ознака-специфічний ефект, найчутливіші U-2 OS, MDA-MB-231 і 5637 (R12, ✔п). Перенесення класифікатора MoA на небачену лінію гірше, ніж усередині лінії (R58, ✔а).
- **[Ф]** Відповідь на інгібітор Aurora залежить від p53/p21: A549 (p53 дикого типу) обмежує ендоредуплікацію, U2OS її не обмежує (R31, ✔а). Це означає, що A549 та U2OS **між собою** вже поводяться по-різному для D — і обидві не p53-мутантні.
- **[І]** MDA-MB-231 мутантний за p53 → можна очікувати інший баланс G2-арешт/ендоредуплікація/загибель, ніж у референсних ліній. Чутливість до топоізомеразних отрут у ліній із p53-мутацією залишається G2-блоком (R26).
- **[Ф]** Належність до підтипу «mesenchymal/claudin-low/basal B» — **UNVERIFIED** за анотацією R56 (анотація не називає підтипи; повний текст не відкривався). Розмір/морфологія розпластаних мезенхімальних клітин як чинник — **[С]**.

## 8. Що здатні та не здатні розрізнити 19 ознак (plate-level)

Не розрізнюються за допомогою 19 plate-level ознак:
1. **C проти D** (і проти A): усі три дають «великі ядра» і зазвичай G2/4N-популяції. Потрібні вміст ДНК, pH3, γH2AX, EdU, мультиядерність.
2. **Зростання площі через щільність проти дії речовини** (розділ 9).
3. **Середнє проти медіани:** референси LINCS агрегуються **медіаною** по клітинах лунки (R63, R3); в 4T1-описі завдання дані «усереднено по клітинах лунки». Субпопуляція гігантських ядер зсуває середнє сильніше, ніж медіану → знак/величина не еквівалентні. Для X агрегування в тексті завдання не вказано — **UNVERIFIED**.
4. **Вміст ДНК** (розділ 1).
5. **Природа «Organelles» об'єктів** (`feature_guide.md`): не визначені в завданні; AGP-сигнал змішує актин, Гольджі та мембрану.

Що **розрізнюється** і варто наводити: напрям ядерної та клітинної площі, середньої яскравості ДНК; зміну кількості ядер як окреме вимірювання; (слабко) максимальну яскравість ДНК.

## 9. Щільність клітин і кількість клітин як конфаундери

- **[Ф]** У JUMP: активні сполуки в середньому мають на ~10 % менше клітин; щільність корелює з активністю негативно (ρ = −0,33) і не пояснює її повністю; регресія щільності не покращила якість («data not shown») (R5, ✔п, частково). Вихідно всі профілі агрегуються на лунку.
- **[Ф]** Активність CP і кластеризація обернено корелюють із кількістю клітин у панелі цитотоксикантів; «gross injury» — найнижчі значення кількості клітин (R15, ✔п).
- **[Ф]** Кількість клітин сама по собі передбачає активність у біоактивних бенчмарках майже як профілі CP (R13, ✔п); у динаміці «морфологічні зміни в цитотоксиків спостерігаються за концентрацій приблизно в десять разів нижчих, ніж ті, за яких помітна загибель» (R13, переказ знайденого на сторінці; цитата не наводиться).
- **[Ф]** **Корекція до `Bonus-X.md`:** стаття «Counting cells» (R13) не обговорює кількість клітин як конфаундер **per-cell ознак** або класифікації MoA (перевірено за текстом сторінки); стаття SPACe (R12) підтверджує відмінності між лініями, але не ефект щільності (у ній кількість клітин трапляється як поріг QC). Ці два посилання в `Bonus-X.md` підтверджують відповідні твердження лише частково; конфаундинг щільністю краще підкріплювати R5 та R15.
- **[І]** Класичний механізм: за меншої щільності клітини, що залишилися, розпластуються, площа клітини й ядра зростає; клітини, які вижили, нерепрезентативні (завдання, p.3 «особливості даних»). Пряму опубліковану кількісну залежність «площа ↔ щільність» для CP я не перевіряв — **UNVERIFIED**.
- **[І]** Для референсів C (втрата 60–93 %) трійка 12/12 та 15/15 може частково відображати ефект щільності. Перевірка, яку можна зробити на вже завантажених даних: стратифікувати 394 спостереження за кошиками збереження (<30 %, 30–60 %, 60–110 %) і подивитися, чи зберігається трійка всередині класу. На X потрібні контролі щільності (посів за різних щільностей).
- **[Ф]** Кількість ядер ≠ частка живих: рівні EC задані організаторами за окремим тестом життєздатності невідомого типу (завдання, p.2). Метаболічна оцінка життєздатності та кількість клітин можуть розходитися. **[С]** Якщо EC80 отримано за метаболічним тестом, а кількість ядер на EC80 ≈ 86 % контролю, це може вказувати на пригнічення метаболізму/росту без втрати клітин (E або цитостатик), а не на загибель (C/PLK); старі клітини метаболічно активні (R29) — тест «живості» для них залишається високим. Не перевірено.

## 10. Застереження

- Усі «очікувані» знаки — гіпотези з літератури для інших ліній та інших умов. Головний коригувальний факт: публічні референси для C — це режим вираженої втрати клітин (7–44 % від DMSO), а для X — ~86 %.
- Час експозиції X не вказано в завданні; порівняння з 48 год референсів приблизне.
- Вихідні джерела не мають одночасно «клітинна лінія + режим + клас» (див. `extra_references.md`).
- Цитування: оригінальних робіт щодо трійки «площа ядра↑ + яскравість ДНК↓ + площа клітини↑» як окремої ознаки в літературі я не знайшов; коректніше називати її **емпіричною, знайденою в даних проєкту**, а не літературною сигнатурою.

## Література (усі записи звірено з Crossref/Europe PMC; позначка ✔п/✔а/◐ — див. розділ 0)

**Метод і дані**
- R1 ◐ Bray M-A et al. *Cell Painting, a high-content image-based assay for morphological profiling using multiplexed fluorescent dyes.* Nat Protoc 2016;11:1757–1774. https://doi.org/10.1038/nprot.2016.105 — протокол; у сесії перевірено лише запис і канальну схему із завдання.
- R2 ◐ Cimini BA et al. *Optimizing the Cell Painting assay for image-based profiling.* Nat Protoc 2023;18:1981–2013. https://doi.org/10.1038/s41596-023-00840-9
- R3 ✔п Way GP et al. *Morphology and gene expression profiling provide complementary information for mapping cell state.* Cell Syst 2022;13:911–923.e9. https://doi.org/10.1016/j.cels.2022.10.001 (PMC10246468) — LINCS, A549, 48 год, 6 доз 0,04–10 мкМ, мітки MoA з Drug Repurposing Hub, медіанне агрегування, другий батч A549/MCF7/U2OS 6/24/48 год; «не спостерігали високої клітинної смерті» на цих дозах; у тексті 1 327 речовин і контролів (README репозиторію: 1 571 речовина — розбіжність).
- R4 ✔п Chandrasekaran SN et al. *Three million images and morphological profiles of cells treated with matched chemical and genetic perturbations.* Nat Methods 2024;21:1114–1121. https://doi.org/10.1038/s41592-024-02241-6 (cpg0000 пілот: U2OS та A549, 24 і 48 год, 5 мкМ, 1 000 клітин/лунка).
- R5 ✔п Chandrasekaran SN et al. *JUMP Cell Painting chemical dataset: Morphological map of 115,796 compounds in human cells* (кол. «…136,000 chemical and genetic perturbations»), bioRxiv 2023, v3. https://doi.org/10.1101/2023.03.23.534023 — U2OS, 48 год, 10 мкМ, source_7 0,625 мкМ (виключено з основного аналізу), TARGET2 5 мкМ, залежність від щільності клітин.
- R6 ✔а Wawer MJ et al. PNAS 2014;111:10911–10916. https://doi.org/10.1073/pnas.1410933111 — профілювання >30 000 сполук для побудови бібліотек.
- R7 ✔а Gustafsdottir SM et al. *Multiplex cytological profiling assay to measure diverse cellular states.* PLoS ONE 2013;8:e80999. https://doi.org/10.1371/journal.pone.0080999
- R8 ✔а Caie PD et al. *High-content phenotypic profiling of drug response signatures across distinct cancer cells.* Mol Cancer Ther 2010;9:1913–1926. https://doi.org/10.1158/1535-7163.MCT-09-1148 — MCF7 дикого типу та мутантний p53, Ovcar3, MiaPaCa2 (набір у Gallery: cpg0010 = BBBC021).
- R9 ✔а Ljosa V et al. *Comparison of methods for image-based profiling…* SLAS Discov 2013;18:1321–1329. https://doi.org/10.1177/1087057113503553 — гетерогенна відповідь клітин.
- R10 ◐ Ljosa V, Sokolnicki KL, Carpenter AE. *Annotated high-throughput microscopy image sets for validation.* Nat Methods 2012;9:637. https://doi.org/10.1038/nmeth.2083
- R11 ◐ Caicedo JC et al. *Data-analysis strategies for image-based cell profiling.* Nat Methods 2017;14:849–863. https://doi.org/10.1038/nmeth.4397
- R12 ✔п Stossi F et al. *SPACe…* Nat Commun 2024;15:10170. https://doi.org/10.1038/s41467-024-54264-4 (PMC11585637)
- R13 ✔п Seal S et al. *Counting cells can accurately predict small-molecule bioactivity benchmarks.* Nat Commun 2026;17. https://doi.org/10.1038/s41467-026-68725-5 (PMC12988037)
- R14 ✔а Seal S et al. *Cell Painting: a decade of discovery and innovation in cellular imaging.* Nat Methods 2025:254–268. https://doi.org/10.1038/s41592-024-02528-8
- R15 ✔п Dahlin JL et al. *Reference compounds for characterizing cellular injury in high-content cellular morphology assays.* Nat Commun 2023;14:1364. https://doi.org/10.1038/s41467-023-36829-x (PMC10011410)
- R16 ✔а Sutherland JJ et al. *A robust high-content imaging approach for probing the mechanism of action and phenotypic outcomes of cell-cycle modulators.* Mol Cancer Ther 2011;10:242–254. https://doi.org/10.1158/1535-7163.MCT-10-0720
- R17 ✔а Akbarzadeh M et al. *Morphological profiling by means of the Cell Painting assay enables identification of tubulin-targeting compounds.* Cell Chem Biol 2022;29:1053–1064. https://doi.org/10.1016/j.chembiol.2021.12.009

**A**
- R18 ✔а Jordan MA et al. *Mechanism of mitotic block and inhibition of cell proliferation by taxol at low concentrations.* PNAS 1993;90:9552–9556. https://doi.org/10.1073/pnas.90.20.9552
- R19 ◐ Jordan MA, Wilson L. *Microtubules as a target for anticancer drugs.* Nat Rev Cancer 2004;4:253–265. https://doi.org/10.1038/nrc1317
- R20 ✔а Vasquez RJ et al. *Nanomolar concentrations of nocodazole alter microtubule dynamic instability…* Mol Biol Cell 1997;8:973–985. https://doi.org/10.1091/mbc.8.6.973
- R21 ✔а Gascoigne KE, Taylor SS. *Cancer cells display profound intra- and interline variation following prolonged exposure to antimitotic drugs.* Cancer Cell 2008;14:111–122. https://doi.org/10.1016/j.ccr.2008.07.002
- R22 ✔а Brito DA, Rieder CL. *Mitotic checkpoint slippage in humans occurs via cyclin B destruction in the presence of an active checkpoint.* Curr Biol 2006;16:1194–1200. https://doi.org/10.1016/j.cub.2006.04.043
- R23 ◐ Mitchison TJ. *The proliferation rate paradox in antimitotic chemotherapy.* Mol Biol Cell 2012;23:1–6. https://doi.org/10.1091/mbc.e10-04-0335 (до висновку не входить)

**B**
- R43 ✔п Marks PA. *The clinical development of histone deacetylase inhibitors as targeted anticancer drugs.* Expert Opin Investig Drugs 2010;19:1049–1066 (PMC4077324).
- R44 ✔п Rani H, Ganai SA, Mahadevan V. *Histone deacetylase inhibitors orchestrate epigenetic signalling and alter the nucleoporins and nuclear envelope in cervical cancer.* Transl Oncol 2025;61:102510 (PMC12496249).
- R45 ✔а Cimini D et al. *Histone hyperacetylation in mitosis prevents sister chromatid separation…* Mol Biol Cell 2003;14:3821–3833. https://doi.org/10.1091/mbc.e03-01-0860
- R46 ✔а Nandakumar V et al. *Vorinostat differentially alters 3D nuclear structure of cancer and non-cancerous esophageal cells.* Sci Rep 2016;6:30593. https://doi.org/10.1038/srep30593

**C**
- R24 ◐ Pommier Y et al. *DNA topoisomerases and their poisoning by anticancer and antibacterial drugs.* Chem Biol 2010;17:421–433. https://doi.org/10.1016/j.chembiol.2010.04.012
- R25 ◐ Hsiang YH et al. *Camptothecin induces protein-linked DNA breaks via mammalian DNA topoisomerase I.* J Biol Chem 1985;260:14873–14878. https://doi.org/10.1016/s0021-9258(17)38654-4
- R26 ✔а Bozko P et al. *Influence of G2 arrest on the cytotoxicity of DNA topoisomerase inhibitors toward human carcinoma cells with different p53 status.* Acta Biochim Pol 2002;49:109–119. https://doi.org/10.18388/abp.2002_3827
- R27 ✔а te Poele RH et al. *DNA damage is able to induce senescence in tumor cells in vitro and in vivo.* Cancer Res 2002;62:1876–1883. https://pubmed.ncbi.nlm.nih.gov/11912168/
- R28 ✔а Chang BD et al. *A senescence-like phenotype distinguishes tumor cells that undergo terminal proliferation arrest after exposure to anticancer agents.* Cancer Res 1999;59:3761–3767. https://pubmed.ncbi.nlm.nih.gov/10446993/
- R29 ✔а Roninson IB. *Tumor cell senescence in cancer treatment.* Cancer Res 2003;63:2705–2715. https://pubmed.ncbi.nlm.nih.gov/12782571/

**D**
- R31 ✔а Gizatullin F et al. *The Aurora kinase inhibitor VX-680 induces endoreduplication and apoptosis preferentially in cells with compromised p53-dependent postmitotic checkpoint function.* Cancer Res 2006;66:7668–7677. https://doi.org/10.1158/0008-5472.CAN-05-3353
- R32 ✔а Wilkinson RW et al. *AZD1152, a selective inhibitor of Aurora B kinase, inhibits human tumor xenograft growth by inducing apoptosis.* Clin Cancer Res 2007;13:3682–3688. https://doi.org/10.1158/1078-0432.CCR-06-2979
- R33 ✔а Huck JJ et al. *MLN8054, an inhibitor of Aurora A kinase, induces senescence in human tumor cells both in vitro and in vivo.* Mol Cancer Res 2010;8:373–384. https://doi.org/10.1158/1541-7786.MCR-09-0300
- R34 ✔а Sadaie M et al. *Cell-based screen for altered nuclear phenotypes reveals senescence progression in polyploid cells after Aurora kinase B inhibition.* Mol Biol Cell 2015;26:2971–2985. https://doi.org/10.1091/mbc.e15-01-0003
- R35 ✔а Lénárt P et al. *The small-molecule inhibitor BI 2536 reveals novel insights into mitotic roles of polo-like kinase 1.* Curr Biol 2007;17:304–315. https://doi.org/10.1016/j.cub.2006.12.046
- R36 ✔а Steegmaier M et al. *BI 2536, a potent and selective inhibitor of polo-like kinase 1, inhibits tumor growth in vivo.* Curr Biol 2007;17:316–322. https://doi.org/10.1016/j.cub.2006.12.037
- R37 ◐ Rudolph D et al. *BI 6727 (volasertib)…* Clin Cancer Res 2009;15:3094–3102. https://doi.org/10.1158/1078-0432.CCR-08-2445
- R38 ✔а Harrington EA et al. *VX-680, a potent and selective small-molecule inhibitor of the Aurora kinases…* Nat Med 2004;10:262–267. https://doi.org/10.1038/nm1003
- R39 ✔а Ciceri P et al. *Dual kinase-bromodomain inhibitors for rationally designed polypharmacology.* Nat Chem Biol 2014;10:305–312. https://doi.org/10.1038/nchembio.1471
- R40 ✔а Anastassiadis T et al. *Comprehensive assay of kinase catalytic activity reveals features of kinase inhibitor selectivity.* Nat Biotechnol 2011;29:1039–1045. https://doi.org/10.1038/nbt.2017 (загальна картина проміскуїтету кіназних інгібіторів; конкретно тозасертиб в абстракті не названо)
- R41 ◐ Hauf S et al. *The small molecule Hesperadin reveals a role for Aurora B…* J Cell Biol 2003;161:281–294. https://doi.org/10.1083/jcb.200208092
- R42 ◐ Sells TB et al. *MLN8054 and Alisertib (MLN8237): Discovery of selective oral Aurora A inhibitors.* ACS Med Chem Lett 2015;6:630–634. https://doi.org/10.1021/ml500409n

**E**
- R47 ✔а Fingar DC et al. *Mammalian cell size is controlled by mTOR and its downstream targets S6K1 and 4EBP1/eIF4E.* Genes Dev 2002;16:1472–1487. https://doi.org/10.1101/gad.995802
- R48 ◐ Hay N, Sonenberg N. *Upstream and downstream of mTOR.* Genes Dev 2004;18:1926–1945. https://doi.org/10.1101/gad.1212704
- R49 ✔а Schneider-Poetsch T et al. *Inhibition of eukaryotic translation elongation by cycloheximide and lactimidomycin.* Nat Chem Biol 2010;6:209–217. https://doi.org/10.1038/nchembio.304
- R50 ✔а Garreau de Loubresse N et al. *Structural basis for the inhibition of the eukaryotic ribosome.* Nature 2014;513:517–522. https://doi.org/10.1038/nature13737
- R51 ◐ Fresno M, Jiménez A, Vázquez D. *Inhibition of translation in eukaryotic systems by harringtonine.* Eur J Biochem 1977;72:323–330. https://doi.org/10.1111/j.1432-1033.1977.tb11256.x
- R52 ◐ Chresta CM et al. *AZD8055 is a potent, selective, and orally bioavailable ATP-competitive mTOR kinase inhibitor…* Cancer Res 2010;70:288–298. https://doi.org/10.1158/0008-5472.CAN-09-1751
- R53 ◐ Thoreen CC et al. *An ATP-competitive mammalian target of rapamycin inhibitor reveals rapamycin-resistant functions of mTORC1.* J Biol Chem 2009;284:8023–8032. https://doi.org/10.1074/jbc.M900301200

**Інше**
- R54 ◐ Roukos V et al. *Cell cycle staging of individual cells by fluorescence microscopy.* Nat Protoc 2015;10:334–348. https://doi.org/10.1038/nprot.2015.016
- R55 ✔а Jevtić P et al. *Sizing and shaping the nucleus: mechanisms and significance.* Curr Opin Cell Biol 2014;26:16–27. https://doi.org/10.1016/j.ceb.2014.01.003 — розмір ядра регулюється; рак стадіюють за збільшенням ядер.
- R56 ✔а Neve RM et al. *A collection of breast cancer cell lines for the study of functionally distinct cancer subtypes.* Cancer Cell 2006;10:515–527. https://doi.org/10.1016/j.ccr.2006.10.008 (підтип MDA-MB-231 — UNVERIFIED)
- R57 ✔п Cellosaurus: CVCL_0062 (MDA-MB-231), CVCL_0023 (A-549), CVCL_0042 (U2OS), CVCL_0031 (MCF-7). https://www.cellosaurus.org/
- R58 ✔а Warchal SJ et al. *Evaluation of machine learning classifiers to predict compound mechanism of action when transferred across distinct cell lines.* SLAS Discov 2019;24:224–233. https://doi.org/10.1177/2472555218820805
- R59 ◐ Weisbart E et al. *Cell Painting Gallery…* Nat Methods 2024;21:1775–1777. https://doi.org/10.1038/s41592-024-02399-z
- R60 ◐ Corsello SM et al. *The Drug Repurposing Hub…* Nat Med 2017;23:405–408. https://doi.org/10.1038/nm.4306
- R61 ✔а Seo C et al. *Predicting DNA damage response using synthetic cell painting profiles and experimental analysis.* iScience 2026;115000. https://doi.org/10.1016/j.isci.2026.115000 — CP-моделі передбачали індуктори DDR; підтвердження γH2AX (у розділі 8 як аргумент на користь γH2AX-перевірки).
- R62 ✔п CellProfiler 4.2.4 manual, Measurement modules. https://cellprofiler-manual.s3.amazonaws.com/CellProfiler-4.2.4/modules/measurement.html
- R63 ✔п LINCS репозиторій: https://github.com/broadinstitute/lincs-cell-painting (коміт 0618701); таблиці `profiles/cell_count/*_metadata_cell_count_summary.tsv.gz`.
- R66 ✔п JUMP `jump_metadata_augmented.duckdb`, таблиці `cell_counts`, `well`, `plate`, `repurposing_hub_annotations` (читання віддалено через DuckDB, без повного завантаження).
