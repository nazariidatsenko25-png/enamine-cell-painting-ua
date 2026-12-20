# Слайди захисту · Person 4

П'ять слайдів за [Plan D3](../Enamine-unified.md#7-plan-d). Мова слайдів і нотаток — українська. Усі числа беруться з одного запуску `outputs/<run_id>/`; код слайдів нічого не перераховує, лише вибирає значення за ключем, округлює для показу і рахує рядки, що відповідають ключу (наприклад, `status=correct` у `analysis/validation.csv`).

## План і джерела

| № | Слайд | Що показано | Файл → ключ → поле |
|---|---|---|---|
| 1 | Метод і допуск (P1) | 52 лунки, ряд O замість K, 4 DMSO, 13 умов, журнал відбору, приклад O | `main/wells.csv` (кількість рядків, `condition_id=dmso`, `condition_id=cmpd2_ec20`), `main/warmup.csv` → `condition_id=cmpd2_ec20` → `rms, median_r, signal, count_pct_dmso, count_cv`; `condition_id=dmso` → `rms`; `signal=signal` (кількість); `main/manifest.json` → `selection_steps[i]` |
| 2 | Дози (P2) | RMS за EC20/50/90, % клітин від DMSO, `d20_50`, `d50_90`, тренд, перший signal | `analysis/dose.csv` → `compound=…` → `rms20, rms50, rms90, d20_50, d50_90, trend, first_signal_ec`; `main/warmup.csv` → `condition_id=<c>_<ec>` → `count_pct_dmso` |
| 3 | Структури (P2), EC90 | частка Σp² за каналами, провідна ознака, Jaccard K=5/10, однакові знаки | `analysis/channels.csv` → `condition_id&channel` → `share`; `analysis/drivers.csv` → `condition_id&rank=1` → `feature_id, median_z, share`; `analysis/overlap.csv` → `ec&compound_a&compound_b&k` → `jaccard, sign_agreement` |
| 4 | Розрізненність (P2) | сітка 12 × 3, вірно/помилки/відмови з 12, стійкість до DMSO | `analysis/validation.csv` → `method&condition_id` → `status;predicted`, кількість `method&status`; `analysis/sensitivity_summary.json` → `compound` → `unchanged, changed, unknown`; `analysis/sensitivity.csv` → `valid=0` (кількість) |
| 5 | Бонус X (P3) | експеримент X, головні зміни при EC80, число ядер, п'ять класів за лунками LINCS і JUMP окремо, провідна гіпотеза, головна альтернатива, режим клітин як головне обмеження | `bonus/x_effects.csv` → `ec=EC80;feature_id=x002|x003|x006` → `median_pct, n_above_max, n_below_min`; `bonus/x_counts.csv` → `condition_id` → `nuclei_pct_dmso`; `bonus/joint_sensitivity.csv` → `scenario=baseline;dataset;class_id;pattern=triplet;unit=well|compound` → `passed;total`; `bonus/joint_decision.csv` → `class_id` або `stance=leading|main_alternative` → `stance, class_id, confidence`; `bonus/decision.csv` → `verdict=rejected` (кількість); `bonus/joint_magnitude.csv` → `scenario=all;scale=10;class_id` → `min_distance, nearest_compound`; `bonus/joint_compounds.csv` → список сполук лідера; `bonus/assessment.json` → `count_regime`, `discrimination`; `bonus/reference_signs.csv` і `reference_plan.csv` → кількість знаків, URL джерел |

Кожне значення має рядок у `slide_sources.csv` (`slide,claim_id,run_id,artifact,row_key,field,display_value,source_url`). Складний ключ записано через `&`, `*` означає всі рядки. CV показано у відсотках, у `display_value` вказано перерахунок, наприклад `24,4 % (count_cv=0.2445×100)`. Формат чисел — десяткова кома, мінус «−».

Канал без ознак (`share` порожній) показано як `NA`, а не як нуль. Слайд 3 обрано на EC90; повні таблиці — в демо.

### Слайд 5

Кожна частка лунок показана як `n/N` із `joint_sensitivity.csv` (рядки `scenario=baseline`, основний патерн), окремо для LINCS і JUMP; смужка поруч — лише геометрія. Клас провідної гіпотези, її впевненість і головна альтернатива беруться з `joint_decision.csv`, число формально відхилених — із `decision.csv` (стан етапу «неповний» показано, не приховано). Режим числа клітин (`count_regime`) і результат розрізнення відомих сполук за знаками (`discrimination`) — з `assessment.json`; ці значення лежать у `slide_claims.csv`, а не в `slide_sources.csv` (немає однозначної клітинки CSV). Жодну частку не названо ймовірністю класу: в обмеженні, висновку та нотатках стоїть «не ймовірність класу». Нотатки доповідача мають розділи: що це, що змінилося, як порівняли, гіпотеза, метод виключення, головна альтернатива, межі, ймовірні питання.

Слайд 5 будується лише тоді, коли в `bonus/` є `decision.csv`, `evidence.csv`, `joint_decision.csv`, `joint_sensitivity.csv`, `joint_magnitude.csv`, `joint_compounds.csv`, `x_effects.csv`, `assessment.json`. Інакше збирається чотирислайдова версія (як без бонусу), а в `warnings` з'являється пояснення.

## Режими

- **Шаблон** (`run_id = pending`). Залишаються лише факти завдання (52, 13, 238, 19, B02–B05, O02–O05, ≈ 3/12). Інші значення — `— (очікує final01)`, графіки замінено рамкою «Дані з'являться після запуску final01».
- **Синтетика** (`synthetic: true` у маніфестах). На кожному слайді напис «СИНТЕТИКА — не для захисту» і водяний знак. Будувати лише в тимчасовий каталог, не в `slides/`.
- **Реальні дані**. Без мітки. Змішані прапорці `synthetic`, інший `run_id` у маніфесті, змінений SHA-256 файлу або каталог етапу без маніфесту зупиняють збірку (`ValueError`). Відсутній етап дає «очікує P1/P2/P3», а не числа.

## Збірка

З кореня репозиторію (потрібні `uv`, Node з `frontend/node_modules`, Keynote):

```bash
# шаблон у slides/ (enamine.pptx, enamine.pdf, slide_sources.csv)
slides/build.sh

# затверджений запуск (повний набір: build.sh сам запечатує PPTX і PDF за запуском)
slides/build.sh outputs/final01 outputs/final01-slide-build
uv run --offline --no-sync python -m enamine package --run-id final01 --slides outputs/final01-slide-build

# покроково
uv run --locked python -m enamine.frontend.slides --run-dir outputs/final01 --out /tmp/sl
node frontend/scripts/slides.mjs --data /tmp/sl/slide_data.json --out /tmp/sl/enamine.pptx
slides/export_pdf.sh /tmp/sl/enamine.pptx /tmp/sl/enamine.pdf
```

Перевірки: `uv run --locked pytest -q tests/frontend/test_slides.py`.

## Експорт PDF

LibreOffice немає. `slides/export_pdf.sh` копіює PPTX у тимчасову папку контейнера Keynote (`~/Library/Containers/com.apple.iWork.Keynote/Data/tmp/`), бо файл поза контейнером викликає діалог доступу. Потім через AppleScript експортує PDF, закриває документ без збереження і прибирає копію. Варіант `powerpoint` (`slides/export_pdf.sh IN OUT powerpoint`) використовує той самий підхід, але в цій сесії не перевірений: PowerPoint чекав на відповідь у діалозі «Grant File Access».

`pptxgenjs` 4.0.1 записує в книгу даних діаграми `ref="A1:B4'"`. PowerPoint це приймає, Keynote мовчки пропускає діаграми. `slides.mjs` виправляє вбудовані xlsx і прибирає записи папок із ZIP.

## Прив'язка до запуску

`slide_sources.csv` містить `run_id` запуску, з якого побудовано колоду; `pack.build.check_sources` вимагає `run_id == ім'я каталогу запуску`, а `verify_slide_bundle` перебудовує дані слайдів із запуску і порівнює їх із CSV, PPTX, PDF і `slide_manifest.json`. Тому колоду для здачі потрібно будувати з кінцевого запуску ПІСЛЯ останньої зміни коду: хеш `src/**/*.py` входить до маніфестів етапів, і правка будь-якого `.py` (зокрема `frontend/slides.py`) робить старі запуски недійсними. Копія в `slides/` — довідкова: після кінцевого запуску її оновлюють файлами з `outputs/<run_id>-slide-build/` (`enamine.pptx`, `enamine.pdf`, `slide_sources.csv`).

## Обмеження

- Шрифти Georgia (заголовки) і Arial (текст) є в macOS і Windows; Calibri/Cambria тут доступні лише всередині Office, тому Keynote підставив би інші.
- Підписи значень на діаграмах форматує застосунок за локаллю системи (на цьому Mac — кома). У таблицях і картках кома задана явно.
- PDF зроблено через Keynote, не через PowerPoint: розташування може трохи відрізнятися від показу в PowerPoint. Перевірки на фізичному проєкторі не було.
- Реальних результатів ще немає. Шаблон у `slides/` не містить чисел запуску. Після `final01` P1 переносить три файли в `delivery/`.
