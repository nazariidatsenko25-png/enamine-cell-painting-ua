# P3 · Бонус X і біологічна інтерпретація

**Гілка** `codex/bonus-research` · [Промпт P3](../../prompts/03-bonus-research.md) · [Plan C](../Enamine-unified.md#6-plan-c)

**Мета.** Підготувати перевірюваний опис фенотипу X та аргументацію за класами A–E. Передати P4 тези щодо X і біологічну перевірку висновків 4T1.

**Файли.** Код у `src/enamine/bonus/`, тести в `tests/bonus/`, параметри в `configs/bonus.toml`. Також `references/` і `docs/biology/`. Використовуй pandas, NumPy, Matplotlib, за потреби pyarrow із групи references. Вихід — `outputs/<run_id>/bonus/`. [Правила команди](README.md).

**Спочатку перевір** 65 сторонніх лунок, різні групи Organelles, нульовий розкид, несумісні референси та гіпотези без доказів. Кроки 1–5 незалежні від результатів P1 і P2.

## P3.1 · G0 · Зафіксувати правила до перегляду ефектів

- [x] Перевір доступ до [LINCS](https://github.com/broadinstitute/lincs-cell-painting) і [JUMP](https://github.com/jump-cellpainting/datasets). Користуйся [Cell Painting Gallery](https://github.com/broadinstitute/cellpainting-gallery) для пошуку доступних профілів. Збережи версії джерел і критерії вибору доз і представників A–E.
  - ✔ 19.12 · обидва джерела доступні через HTTPS, версії закріплено: LINCS `0618701`, JUMP `016e865`. Критерії вибору — `docs/biology/bonus_methodology.md`, розділи 3–4. Дані: публічні метадані, значення X не відкривалися.
- [x] Заповни `references/plan.csv` і `references/feature_map.csv` за їхніми наявними заголовками. Для кожного ref_id зафіксуй джерело, анотацію класу, лінію, час, дозу та конкретну порівнянну ознаку. Розділяй середню та сумарну інтенсивність. Позначай unmapped із причиною. Не передавай вимірювання X зовнішнім сервісам.
  - ✔ 19.12 · `uv run --locked python -m enamine.bonus.references` → 752 ref_id в обох таблицях із `references/compounds.csv` (36 рядків) і `references/measurements.csv` (38 рядків). 7 вимірювань зіставлено (3 exact, 4 approximate), 12 unmapped із причиною.
- [x] До інтерпретації X запиши правила вибору в `docs/biology/bonus_methodology.md`. У разі недоступності джерела зафіксуй прогалину та продовжуй локальну частину. У `tests/bonus/test_references.py` заклади відмову в разі дублювання ref_id або незбігу ключів таблиць. Запусти `uv run --locked pytest -q tests/bonus/test_references.py`.
  - ✔ 19.12 · `uv run --locked pytest -q tests/bonus/test_references.py` → 14 passed. Прогалини джерел записано в розділі 8 методики.

## P3.2 · G0–G1 · Перевірити область X

- [x] У `tests/bonus/test_scope.py` порівняй імпорт `tests/fixtures/synthetic/bonus/input.csv` із `wells.csv` із тієї самої теки. Зміни значення всіх 65 лунок поза областю. Вихід не має змінитися. Дубль I15 і відсутність H14 мають блокувати оброблення.
  - ✔ 19.12 · synthetic · `uv run --locked pytest -q tests/bonus/test_scope.py` → 18 passed.
- [x] Реалізуй `read.py::read_bonus(path: Path, contracts: Path) -> DataFrame`. Перевір заголовки та координати, вибери H14–L17 із 85 рядків до обчислення контролю. I/J/K у колонках 15, 16, 17 дають відповідно EC80, EC50, EC20. Решта 11 усередині області — DMSO.
  - ✔ 19.12 · real · 85 рядків → 20 лунок, dmso 11, x_ec80 3, x_ec50 3, x_ec20 3, координати унікальні.
- [x] Використовуй `contracts/bonus_features.csv` для 19 полів x001–x019. Збережи відмінність Organelles, Organelles 1 та Organelles 2. Немає wv2 і текстур. У `bonus/wells.csv` 20 унікальних лунок. `uv run --locked pytest -q tests/bonus/test_scope.py`. Передай P1 і P4 статус 20/11/9.
  - ✔ 19.12 · synthetic і real · 19 ознак x001–x019, три групи Organelles і чотири канали роздільні. Статус 20/11/9 для P1 і P4 підтверджено на реальному файлі. Запис `bonus/wells.csv` у каталог запуску — крок P3.5.

## P3.3 · G1–G2 · Описати профіль і кількість клітин

- [x] У `tests/bonus/test_independence.py` перевір, що гілка X працює без файлів 4T1. Заборони виклик fit із warm-up, розрахунок RMS і поріг кореляції 0,8. Окрема перевірка за однакових значень контролю має зберігати delta та причину відсутності z.
  - ✔ 19.12 · synthetic · `uv run --locked pytest -q tests/bonus/test_independence.py` → 14 passed.
- [x] У `profile.py::summarize(wells)` для кожної ознаки рахуй за 11 DMSO середнє, медіану та вибіркову SD. Для кожного EC збережи три повтори I/J/K, їхню медіану, delta від медіани контролю та median_z відносно середнього контролю. Напрямок і n_same визначай за delta згідно з C3.
  - ✔ 19.12 · synthetic · реалізовано, числа звірено з модулем statistics. 19.12 запущено на реальному X: 57 рядків.
- [x] Для x001 і x005 порахуй середні та відсотки від власних DMSO. Зістав падіння чисельності зі зміною ознак, не підміняючи спостереження висновком про загибель клітин.
  - ✔ 19.12 · real · x001 і x005 збігаються в усіх 20 лунках; ядер 95,3 % / 98,4 % / 85,6 % від DMSO на EC20 / EC50 / EC80. Зростання площі ядра та клітини помітне за майже збереженої чисельності.
- [x] `uv run --locked pytest -q tests/bonus/test_independence.py`. Перевір 57 унікальних пар ec + feature_id у `x_profiles.csv` і чотири рядки в `x_counts.csv`. Показники двох лічильників не змішувати.
  - ✔ 19.12 · real · `pytest -q tests/bonus/test_independence.py` — 14 passed; 57 унікальних пар, 4 рядки `x_counts.csv`.

## P3.4 · G2 · Зовнішнє звіряння та вилучення A–E

- [x] Реалізуй `compare.py::compare_references(plan, mapping, profiles)`. Зіставляй напрямки змін окремих вимірювань усередині кожного джерела відносно його власного контролю. Не порівнюй повні вектори різних ліній. Враховуй усі обрані дози та суперечливі результати. Збережи `reference_plan.csv` і `reference_signs.csv` разом з URL і контрольними сумами витягів за схемою.
  - ✔ 19.12 · real · `compare.py::reference_signs` і `compare_references`; 51 планшет LINCS і 92 витяги JUMP, 3416 знаків відносно DMSO того самого планшета. Сигнатура ширша, ніж у плані: додано counts, compounds, classes і діапазон контролю.
- [x] В `evidence.csv` окремо розбери A — мікротрубочки, B — HDAC, C — топоізомерази, D — Aurora/PLK, E — синтез білка та mTOR. Для кожного спростування вкажи спостережуваний EC, ID, величину, три вихідні повтори через посилання на профіль, знак референсу, ref_id, вплив кількості клітин та альтернативу. Відсутність ознаки не доводить суперечності.
  - ✔ 19.12 · real · 285 рядків `evidence.csv` (5 класів × 3 EC × 19): до крайового правила 7 support, 0 conflict, 98 mixed, 180 unmapped; після нього 7 support, 1 conflict, 97 mixed, 180 unmapped. Правила надійності знака X уточнено після першого звіряння — `bonus_methodology.md`, розділ 10.
- [x] Реалізуй `decision.py::validate_decision(evidence, decision)`. `decision.csv` містить п'ять класів і одну selected. Для complete потрібні чотири обґрунтовані rejected і перевірка обох баз. За браку свідчень позначай unresolved та incomplete, поясни, чого бракує. Підготуй `moa.md`.
  - ✔ 19.12 · real · `references/decision.csv`: C selected (попередньо), A, B, D, E unresolved; статус incomplete. `docs/biology/moa.md` перелічує, чого бракує. C і D підтримано тими самими трьома рядками.
  - ✔ 19.12 · real · release-fixes: після `python -m enamine.bonus.fetch` (51 планшет LINCS, 92 вивантаження JUMP) `pytest -q -rs tests/bonus/test_run.py` — 7 passed, 0 skipped; на `final01` `reference_signs.csv` = 3416 рядків, `evidence.csv` = 285 рядків (7 support, 1 conflict, 97 mixed, 180 unmapped) після `cd28971` (було 0 conflict), `bonus` → incomplete: «decision incomplete: classes without a counted contradiction remain unresolved». `decision.csv` і `moa.md` із `cd28971` прийнято як є; `validate_decision` їх приймає.
  - ✔ 19.12 · real · підмінений CSV бонусу (один байт `\n` у кінці) відхиляється `ValueError` із назвою файлу, очікуваним і фактичним sha256 (`tests/bonus/test_run.py::test_real_table_with_appended_newline_is_refused_with_both_hashes`).
- [x] У `tests/bonus/test_evidence.py` перевір відхилення двох selected, відсутнього ref_id, порожньої суперечності за rejected і підміни unmapped на conflict. Запусти `uv run --locked pytest -q tests/bonus/test_evidence.py tests/bonus/test_references.py`.
  - ✔ 19.12 · synthetic · `pytest -q tests/bonus/test_evidence.py tests/bonus/test_references.py` — 35 passed.

## P3.5 · G2–G3 · Підготувати постачання

- [x] У `plots.py` створи `figures/x.png` із 19 ознаками, трьома EC та окремою смугою чисельності. Для вирішальних ознак покажи повтори. В `__init__.py::run(raw_dir: Path, out: Path, config: Path) -> Path` зв'яжи кроки, поверни шлях до `manifest.json`.
  - ✔ 19.12 · real · `plots.py::plot_x`, `__init__.py::run`; `verify_stage` приймає теку. Без витягів референсів або на синтетиці записуються три основні таблиці та рисунок зі статусом incomplete і причиною.
- [x] Виконай `uv run --locked pytest -q tests/bonus`. Після підключення CLI перевір `uv run --offline --no-sync python -m enamine bonus --config configs/base.toml --run-id dev01`. Інтернет для повторного запуску не потрібен за підготовленого локального кешу. Передай P1 статус і P4 матеріали для п'ятого слайда.
  - ✔ 19.12 · real · `pytest -q tests/bonus` — 76 passed; `uv run --offline --no-sync python -m enamine bonus --config configs/base.toml --run-id dev01` і dev02, потім `verify --run-id dev01 --compare dev02 --stage bonus` — збіглися. Витяги референсів готує окремий мережевий крок `python -m enamine.bonus.fetch`.

## P3.6 · G2–G5 · Перевірити біологічні висновки

- [x] У `docs/biology/` підготуй `feature_guide.md` і `scientific_sources.md`. Розрізняй об'єкт, канал і тип вимірювання. Для wv3 врахуй сегментацію, для AGP — неоднозначність сигналів. Не називай x018 доказом зміни мікротрубочок.
  - ✔ 19.12 · `feature_guide.md` і `scientific_sources.md` написано; сім DOI перевірено через doi.org.
- [x] Після отримання `analysis/findings.csv` перевір чотири висновки за вихідними числами. У `biological_interpretation.md` пов'яжи спостереження з об'єктами та каналами, вкажи обмеження через щільність і відбір вижилих. Передай P2 зауваження до його файлів, не змінюючи їх.
  - ✔ 19.12 · real · чотири висновки звірено з `dose.csv`, `warmup.csv`, `drivers.csv`, `channels.csv`, `overlap.csv`, `validation.csv` запуску на реальному 4T1; `biological_interpretation.md` написано, зауваження для P2 та P4 у ньому та в коментарі до PR #5.
- [ ] Підготуй `jury_questions.md` із 15–20 питаннями та відповідями українською. Звір із P4 посилання та формулювання на слайдах. Якщо B не готовий, надішли доступну частину C і перелічи конкретні висновки, які ще не перевірено.
  - ◐ 19.12 · `jury_questions.md`: 20 питань і відповідей українською щодо бонусу X. Звіряння зі слайдами P4 ще не зроблено.
