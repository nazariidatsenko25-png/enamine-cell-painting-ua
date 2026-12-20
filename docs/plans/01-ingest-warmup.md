# P1 · Імпорт, warm-up та інтеграція

**Гілка** `codex/ingest-warmup` · [Промпт P1](../../prompts/01-ingest-warmup.md) · [Plan A](../Enamine-unified.md#4-plan-a) · [Plan D](../Enamine-unified.md#7-plan-d)

**Мета.** Надати P2 перевірюваний імпорт і повторно застосовуваний відбір. Випустити 13 рядків допуску, потім зібрати результати всіх учасників під одним ID.

**Файли.** У `src/enamine/` відповідаєш за `ingest/`, `warmup/`, `pack/`, `cli.py` та точки входу пакета. Також за `configs/base.toml`, `contracts/`, спільні фікстури, `tests/warmup/`, `tests/integration/`, залежності Python, README та загальну документацію. Не реалізуй чужі етапи. Стек — Python 3.12, pandas, NumPy, SciPy, pytest, uv.

**Спочатку перевір** карту O/K, точний лічильник, два різні CV, неповні кореляції та змішування запусків. Використовуй [порядок роботи та передавання результатів](README.md). Усі шляхи Python нижче подано від `src/enamine/`.

## P1.1 · G0 · Перші 30 хвилин

- [x] Перевір `configs/base.toml`, обидва словники та `contracts/io.json`. Запусти `uv run --locked pytest -q tests/integration/test_contracts.py`. Мають пройти обидві перевірки імпорту фікстур.
- [ ] Узгодь із P2 сигнатури `read_main`, `fit` і `transform` із розділу 2. Із P2–P4 затвердь `pack/manifest.py::write_manifest(out: Path, metadata: dict) -> Path`. Поля описано в розділі 8. Фіксуй спільний `run_id`, схему, походження, хеші та розмір файлів. Сам маніфест не хешувати.
- [x] У `tests/integration/test_manifest.py` задай перевірку, що зміна одного байта артефакту виявляється та файл за межами каталогу не додається. Реалізуй запис і читання маніфесту. Перевір `uv run --locked pytest -q tests/integration/test_manifest.py`. Передай колегам інтерфейс та один приклад на синтетиці.

## P1.2 · G1 · Імпорт до фільтрації

- [x] Створи `tests/warmup/test_import.py`. На `tests/fixtures/synthetic/main/input.csv` очікуй точної рівності ключів, порядку полів і чисел із сусіднім `wells.csv`. Заміни O02 на K02, продублюй B02, зміни WELL LABEL і заголовок лічильника окремо. У кожному випадку вимагай помилку з координатою або назвою поля.
- [x] У `ingest/schema.py` та `ingest/read.py` реалізуй `read_main(path: Path, contracts: Path) -> DataFrame`. Звір шість метаданих, нормалізуй B - 2 у B02, зв'яжи карту один до одного. Вибери 238 колонок за словником. Залиш усі 52 лунки, включно з малоклітинними. Заборони мовчазне заповнення NA.
- [x] Запусти `uv run --locked pytest -q tests/warmup/test_import.py`. У таблиці 52 унікальні well, 13 груп по чотири. Виклади для P2 схему та спосіб локально отримати `main/wells.csv`. Вхідні вимірювання до Git не додавай.

## P1.3 · G1 · Відбір і нормалізація

- [x] У `tests/warmup/test_selection.py` перевір окремо рівність CV порогу 0,001, рівність модуля r порогу 0,95, негативну кореляцію, вилучення f002, f003, f004, f006 на синтетиці та незалежність від перестановки стовпців. Для межових порівнянь тестуй сам предикат без округлення.
- [x] У `warmup/select.py` реалізуй `fit(wells, features, excluded=())`. Спочатку винятки експерименту, потім константи, CV за DMSO та жадібний відбір за priority. Записуй причину та конфліктуючий ID. В обов'язковому запуску excluded порожній. Контрольна маска зі snapshot використовується лише в тесті.
- [x] Реалізуй `transform(wells, selection)` без повторного обчислення параметрів. Fit має приймати 52 рядки в A або 36 у B. Transform приймає і 16 відкладених лунок без власного DMSO. Перевір нульове середнє, нульову SD за A2 та відсутність зміни selection.
- [x] Запусти `uv run --locked pytest -q tests/warmup/test_selection.py`. **Перше передавання P2** — ревізія імпорту та fit/transform, команда перевірки та перелік відомих обмежень. Не чекай пакування.

### Перевірка G0–G1 · P1.1–P1.3

- `uv sync --locked --all-extras`, `uv run --locked python -m enamine check-setup --raw` — 21 схема, обидва локальні CSV збіглися з SHA-256 зі snapshot. Звірено розділ 03 PDF організатора, карту, словники та налаштування. Контракти v1 без змін.
- `uv run --locked pytest -q tests/integration/test_contracts.py tests/integration/test_manifest.py tests/warmup/test_import.py tests/warmup/test_selection.py` — 39 passed (synthetic). До реалізації функції були відсутні. Незалежне рев'ю виявило рядковий priority, регресію закрито.
- Real 4T1, `g1/main/wells.csv` в outputs, 52 рядки, 5 ключових колонок і 238 вимірювань, 13 × 4. Для P2 з кореня після встановлення:

```python
from pathlib import Path
import pandas as pd
from enamine.ingest.read import read_main
from enamine.warmup.select import fit, transform

w = read_main(next(Path("data/raw/main-task").glob("*.csv")), Path("contracts"))
out = Path("outputs/g1/main")
out.mkdir(parents=True, exist_ok=True)
w.to_csv(out / "wells.csv", index=False, mode="x")
s = fit(w, pd.read_csv("contracts/main_features.csv"))
z = transform(w, s)
```

Перевірено всі 108 ID за snapshot. На 36 train і 16 test для EC20/50/90, full 117/99/104, excluded=("f001","f088") 116/98/104. P2 має окремо підтвердити B і O. Для P2–P4 приклад `write_manifest(out, {"run_id": "synthetic", "synthetic": True})` у test_manifest.py. Шляхи від каталогу етапу, rows і size_bytes, сам маніфест вилучено. Сигнатури розділу 2 реалізовано для імпорту та відбору, підтвердження колег ще не отримано.

## P1.4 · G1 · Таблиця допуску

- [x] У `tests/warmup/test_metrics.py` задай приклади RMS([3, −4]) = √12,5, медіани шести r, межового 0,8 та однієї невизначеної пари. Очікуй `unknown` і причину, якщо кількість допустимих пар менша за шість.
- [x] У `warmup/metrics.py::run(wells, out)` розрахуй count за f001 до відбору, CV за чотирма повторами умови, % від DMSO. За чотирма векторами z візьми покомпонентну медіану, потім RMS. Відтворюваність рахуй за окремими векторами, зберігаючи всі пари.
- [x] Підключи `validate` і `warmup` у `cli.py`. Збережи шість таблиць `main/` з `io.json` і маніфест. Запусти `uv run --locked pytest -q tests/warmup` і за наявності даних `uv run --offline --no-sync python -m enamine warmup --config configs/base.toml --run-id p1check`.
- [x] На вихідному хеші порівняй 238 → 238 → 233 → 108, 13 рядків, 78 пар. Передай P2 на незалежну перевірку B і O, P4 — перевірений комплект. Не фіксуй допуск лише за збігом числа 108.

### Перевірка G1 · P1.4

- `uv run --locked pytest -q tests/warmup` — 41 passed (synthetic). `test_metrics.py`, 5 тестів: RMS, медіана шести r, межа 0,8 через `nextafter`, неповні пари → `unknown`, нульовий count, нульовий DMSO блокує запуск. До реалізації модуль `metrics` був відсутній.
- `uv run --locked pytest -q tests/integration/test_reference.py` — 5 passed (real 4T1, без CSV тести пропускаються). Незалежний перерахунок QA через `statistics`: усі 108 ID, z, профілі, пари та метрики. Бонусний CSV не змінює жодного байта в таблицях A.
- Real 4T1, `uv run --offline --no-sync python -m enamine warmup --config configs/base.toml --run-id p1check`. Ланцюжок `selection_steps` 238 → 238 → 233 → 108, 13 рядків `warmup.csv`, 78 пар, 8 `signal`, 5 `weak`. DMSO: середнє 3007, RMS 0,220884, медіана r −0,378874. O: 2027,75, 6,809763, 0,624184. Збіг із ТЗ точний, контрольні значення в розрахунку не використовуються.
- Передавання: P2 — незалежна перевірка B і O за `outputs/<run_id>/main/`. P4 — завантаження шести таблиць і `manifest.json` (поля `synthetic`, `input_sha256`). Підтвердження колег поки немає.

## P1.5 · G2–G3 · Зв'язати модулі без конфліктів

- [x] У `tests/integration/test_run.py` перевір недоступність B, C і демо окремо. Наявний `check-setup` має працювати за неповної інтеграції. Не підміняй відсутні розрахунки фіктивним успіхом.
- [x] У `cli.py` додай `main`, `bonus`, `demo`, `verify`, `run` і `package`. Імпортуй точки входу колег у момент виклику. A → B обов'язково, C незалежний, P4 отримує каталог запуску та `run_dir / "demo"`. Повтор із зайнятим ID не замінює перевірений результат. Пиши лише у свою зону.
- [x] У `pack/verify.py` перевір невідповідні ID, ключі, схеми, кількість рядків, належність файлів запуску та хеші. У `pack/build.py::build(run_dir, slides)` перенеси дозволені файли та `slides/slide_sources.csv` до delivery. Не додавай вхідні вимірювання, кеші та секрети. За помилки демо використовуй PNG. Неповне C познач явно.
- [x] У `tests/integration/test_package.py` зіпсуй хеш, ID, ключ числа слайда та прапорець походження по одному. Публікація має блокуватися. Запусти `uv run --locked pytest -q tests/integration`.

### Перевірка G2–G3 · P1.5

- `uv run --locked pytest -q tests/integration` — 23 passed: synthetic і real 4T1. `test_run.py` — окремо недоступні `main`, `bonus` і `frontend.build`. Каталог етапу при цьому не створюється. `run` викликає bonus незалежно від A → B, повтор ID і `../escape` відхиляються. `test_package.py` — підміна `run_id`, схеми, прапорця `synthetic`, хешу, рядків, ключа, заголовка та `NaN` у `rms` блокує `verify_stage`. Неправильні run_id, шлях, ключ, поле та значення у `slide_sources.csv` відхиляються.
- Real 4T1, CLI. Два запуски `warmup` (`p1check`, `p1check2`) з `--offline` дали побайтно однакові шість CSV. `verify --run-id p1check --compare p1check2 --stage main` → `complete`. Повтор `warmup --run-id p1check` → код 1, результат не змінено. `run --run-id p1run` → main записано, `main unavailable: enamine.main.run unavailable`, `bonus_status=incomplete`, код 1. `demo` → `NotImplementedError` із заглушки P4. Повний `verify` і `package` блокуються через відсутність `analysis/manifest.json`. Мережевих викликів у `src/enamine` немає.
- `uv run --locked pytest -q tests/integration/test_delivery.py` — 9 passed. Main побудовано на real 4T1, analysis, demo та слайди замінено заглушками за схемами `io.json` і ключами розділу 8. Це не наукові результати й не заміна P2–P4. `build` збирає `delivery/` з README, кодом, lock, таблицями main та analysis, PNG, PPTX, PDF і `slide_sources.csv`. До комплекту не потрапляють `wells.csv`, `data/raw`, `outputs`, кеш і `.env`. Скопійовані файли збігаються за SHA-256. Без демо статус `static` із вказівкою на `validation.png`, без бонусу — `incomplete`. Повторне збирання відхиляється. Підміна `analysis/dose.csv`, застарілий `upstream_sha256` main, чужий run_id, пропуск слайда, неправильне значення, посилання на `wells.csv` і синтетичний конфіг блокують публікацію. Тимчасовий каталог при цьому не залишається. Мутація, що дозволяє `wells.csv`, ронить 3 тести.
- **Залишилося в P1.6.** Шлях `bonus_status=complete` (`check_bonus`) і збирання на реальних модулях P2–P4.

### Правки після злиття гілок P2–P4

- `tests/integration/test_package.py::test_sources_without_git` — збирання з архіву без `.git` має брати всі злиті модулі, а новий неперевірений файл, як і раніше, блокує публікацію. До правки падав: список `pack/build.py` не знав `main/selection.py` (P2), `frontend/slides.py` (P4), `bonus/fetch.py` та `bonus/references.py` (P3). Список доповнено, `uv run --locked pytest -q tests/integration/test_package.py` — 10 passed.
- `duckdb` додано до необов'язкового доповнення `references` (`pyproject.toml`, `uv.lock` оновлено через `uv lock`). Потрібен лише для `python -m enamine.bonus.fetch` (лічильники клітин JUMP), у `run` не використовується. `uv sync --locked --all-extras` ставить його разом з іншим.
- **Зміна `uv.lock` змінює `lock_sha256` в усіх маніфестах.** Запуски, зроблені до цієї правки, перестають проходити `verify` із `lock_sha256 mismatch` (перевірено на `p1check`). Каталоги до фінального прогону потрібно створювати наново: `warmup`, `main` і `verify` на свіжому `lock01` дали `complete` для обох стадій.
- `uv run --locked pytest -q` — 202 passed, 4 skipped (DOM-тести P4 потребують node). `ruff check src tests` — чисто. `ruff format --check` позначає 22 файли в `src/enamine/main`, `src/enamine/frontend` та їхніх тестах: це зони P2 і P4, розбіжність була до моїх правок, сам не чіпаю.

## P1.6 · G4–G5 · Випуск

- [ ] За доступності всіх реалізацій повтори команди D1 у двох чистих каталогах. Якщо гілки ще не об'єднано, проведи ізольовану перевірку за [загальною інструкцією](README.md) і вкажи ревізії. Не змінюй main.
- [x] Перевір точний збіг ID, масок, статусів і рішень. Для чисел використовуй `atol=1e-10, rtol=1e-8`. Звір обраний запуск із P4 до пакування.
- [ ] Запиши в README перевірені команди та обмеження. Передай команді шлях `outputs/final01/delivery/`, звіт verify і статуси main, bonus, demo. Якщо фінальні файли не надійшли, вкажи конкретні відсутні шляхи та не позначай G5 виконаним.

### Перевірка G5 · P1.6, release-fixes (19.12, real)

Гілки `codex/release-fixes` (#10) і `codex/release-rebuild` (влито `cd28971` з #8; цифри нижче — після нього, `final01` перезібрано з нуля). Команди D1 під `sandbox-exec -p '(version 1)(allow default)(deny network*)'`, один чистий клон, без мережі. Референси підготовлено заздалегідь `python -m enamine.bonus.fetch`.

- `uv run --locked pytest -q` — 297 passed, 0 skipped. `validate` → код 0 (4T1: 52 лунки, 238 вимірювань, 13 умов).
- `run --run-id final01` і `run --run-id repeat01` → код 0. `verify --run-id final01 --compare repeat01` → `main: complete, analysis: complete, bonus: incomplete`, розбіжностей немає.
- Контрольні значення попередні: 238 → 238 → 233 → 108, 13 умов, DMSO 3007 / 0,220884 / −0,378874, ряд O 2027,75 / 6,809763 / 0,624184.
- `demo --run-id final01` → код 0, `verify_stage` приймає `demo/`.
- `package --run-id final01 --slides slides/` → `outputs/final01/delivery/`: `core_status=complete`, `demo_status=complete`, `bonus_status=incomplete` (причина: жоден із чотирьох альтернативних класів не відхилено; одна розрахована суперечність B не вважається достатньою підставою для відхилення; попередження «Bonus incomplete: confirm reference evidence and exclusions with P3»). 75 файлів, близько 3 МБ, без `wells.csv` і `data/raw`.
- Не зроблено: повтор у двох окремих чистих каталогах (обидва запуски йшли в одному клоні), оновлення README (розділ «Стан інтеграції» застарів). G5 із цих причин не позначено.

### Перевірка G4 · P1.6, частково

- **Ізольоване збирання** за [загальною інструкцією](README.md). Ревізії: `codex/ingest-warmup` `d31f0c4` (влита в `main` як `d46aad4`), `codex/main-analysis`, `codex/bonus-research` і `codex/frontend-presentation` на `e858ae2`. У `src/enamine/main`, `src/enamine/bonus` і `frontend/build.py` лише заглушки каркаса, `slides/` порожній. Інших клонів із роботою P2–P4 на машині P1 немає. Інтеграційну перевірку проводити немає на чому.
- **D1 для етапу main, real 4T1.** Дві чисті копії `git archive origin/main` (`d46aad4`), у кожній `uv sync --locked --all-extras`. Потім команди D1 під `sandbox-exec` із забороною мережі (перевірено: `curl` і `socket` блокуються). `pytest -q` — 64 passed. `validate` — 52 лунки, 238 вимірювань, 13 умов. `run --run-id final01` і `run --run-id repeat01` — близько 0,9 с, main записано, код 1 через `enamine.main.run unavailable`, `bonus_status=incomplete`.
- **Порівняння.** Шість CSV `main/` у `final01` і `repeat01` збіглися побайтно та з `p1check` із робочого клона. У маніфестах збіглися `input_sha256`, `config_sha256`, `code_sha256`, `lock_sha256` та `selection_steps` = 238/238/233/108. `verify --run-id final01 --compare repeat01 --stage main` → complete. Повний `verify` і `package` → немає `analysis/manifest.json`, `demo` → `NotImplementedError` P4.
- **README.** Додано перевірені команди, таблицю статусів стадій, контрольні значення та розділ «Стан інтеграції».
- **Бракує для G5:** `src/enamine/main/__init__.py::run` та `configs/analysis.toml` (P2), `src/enamine/bonus/__init__.py::run` (P3), `src/enamine/frontend/build.py::build_demo`, `slides/enamine.pptx`, `slides/enamine.pdf`, `slides/slide_sources.csv` (P4). Шлях `outputs/final01/delivery/` не створено, G5 не позначено.
