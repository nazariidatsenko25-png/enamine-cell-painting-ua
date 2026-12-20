# Автономне демо · Person 4

Клієнт і його залежності належать цьому каталогу. За використання Node зберігайте package.json і lock-файл тут. Для Python передбачено інтерфейс src/enamine/frontend/build.py. Реалізація читає перевірені артефакти одного запуску.

Читайте main/, analysis/ і bonus/ одного запуску. Для розробки на синтетиці використовуйте окремий каталог і видиму позначку. Якщо бонус відсутній, відобразіть статус. Не перераховуйте наукові показники у браузері.

Фінальна збірка в outputs/<run_id>/demo/index.html має відкриватися за file:// без мережі. Вбудовуйте дані та ресурси, екрануйте рядки. Окремо зберігайте demo/manifest.json. Шлях до сценарію і критеріїв приймання — [Plan D](../docs/Enamine-unified.md#7-plan-d).

Збірка з кореня: `npm ci --prefix frontend`, потім `python -m enamine demo --run-id final01` і `slides/build.sh outputs/final01 <окремий-каталог-слайдів>`. Для експорту PDF на macOS потрібен Keynote (типово) або PowerPoint. Під час збірки комплект перевіряється за допомогою Node, Swift/PDFKit (macOS) або pdftotext. Без рішення X слайди обмежуються основною частиною.

## Сторінка «Бонус X» і слайд 5

Сторінка читає `bonus/assessment.json` і joint-таблиці (`joint_summary`, `joint_compounds`, `joint_sensitivity`, `joint_ranking`, `joint_magnitude`, `joint_discrimination`, `joint_decision`) через `Stage.file()` із перевіркою хешів маніфесту й схем `contracts/io.json`. Python перевіряє узгодженість таблиць між собою; у разі будь-якої помилки гіпотеза **не показується** (до сторінки не потрапляють ні `assessment`, ні `decision`, ні `moa`), збірка водночас не падає, а в `demo/manifest.json` з'являється попередження. Подробиці — [docs/design/screens.md](../docs/design/screens.md).

Слайд 5 будується з тих самих таблиць (`src/enamine/frontend/slides.py`, `frontend/scripts/slides.mjs`); за відсутності joint-таблиць збирається чотирислайдова версія. Як прив'язати презентацію до запуску та що запускати для підсумкового запуску — у [docs/design/slides.md](../docs/design/slides.md#прив'язка-до-запуску).

Перевірки: `uv run --offline --no-sync pytest tests/frontend -q`; `cd frontend && npm run test:dom` (jsdom, приймає шлях до `index.html` і варіант: `full|incomplete|no-bonus|no-analysis|no-joint|partial|no-review|withheld`).
