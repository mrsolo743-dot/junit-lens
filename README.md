# junit-lens

[![tests](https://github.com/mrsolo743-dot/junit-lens/actions/workflows/tests.yml/badge.svg)](https://github.com/mrsolo743-dot/junit-lens/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

**junit-lens** — CLI-анализатор отчётов тестов в формате **JUnit XML**. Такой формат выдают pytest, Jest, Maven, Gradle, Go и почти любой CI. Инструмент быстро отвечает на три вопроса:

1. **Что упало и почему?** Похожие падения склеиваются в одну причину. Например, 40 тестов с `could not connect to 10.0.7.13:5432` дают одну строку, а не 40.
2. **Что тормозит?** Топ медленных тестов, бюджеты времени и замедлившиеся тесты между прогонами.
3. **Каким тестам нельзя верить?** По истории прогонов находятся нестабильные (flaky) тесты, а также тесты, которые сломались, починились или падают всегда.

Нужен только Python 3.9+ без внешних зависимостей. HTML-отчёт состоит из одного файла и работает офлайн.

![HTML-отчёт](docs/report.png)

## Возможности

- **Разбор JUnit XML** из любых популярных генераторов: `testsuites`/`testsuite`, вложенные сьюты, пространства имён, `failure`/`error`/`skipped`, `system-out`/`system-err`. Время понимается в форматах `1,234.5` и `250ms`. Перезапуски в стиле Maven Surefire (`flakyFailure`, `rerunFailure`) и дубли кейса после ретраев тоже учитываются.
- **Слияние шардов**: несколько файлов, папка или шаблон `reports/*.xml` превращаются в один прогон. Команда `merge` записывает его обратно в XML.
- **Кластеры падений**. Из сообщения убираются изменчивые части (числа, IP, UUID, пути, хэши, даты, адреса `0x…`), после чего падения группируются по типу ошибки и сигнатуре.
- **История и нестабильные тесты**. У каждого теста есть временная линия вида `PFPPRF`. Вердикты:
  - *стабилен*;
  - *нестабилен* (статус переключался больше одного раза или тест проходил только после перезапуска);
  - *сломался* (`PPPFFF`);
  - *починен* (`FFPPP`);
  - *сломан* (падает всегда).

  Оценка нестабильности 0…1 учитывает поправку на малое число прогонов.
- **diff двух прогонов**: новые падения, по-прежнему падающие, починенные, новые и удалённые тесты, замедлившиеся и ускорившиеся (с порогами по кратности и по секундам).
- **Пороги для CI**: `--fail-on failures|errors|none`, `--min-pass-rate`, `--max-test-time`, `--max-total-time`, `--no-flaky`, `--fail-on-new`, `--fail-on-flaky`.
- **Форматы**: текст, JSON, Markdown (для комментария в PR или `$GITHUB_STEP_SUMMARY`), аннотации GitHub Actions (`::error file=…,line=…`), автономный HTML.
- **HTML-отчёт**: показатели, график истории прогонов, причины падений с трейсбеками, таблица всех тестов (поиск, фильтры по статусу и модулю, сортировка, раскрытие stdout/stderr), вкладки «Нестабильные», «Медленные», «Модули». Есть светлая и тёмная тема, вёрстка адаптирована для телефона.
- **Безопасность**: XML с `<!ENTITY>` отклоняется (защита от XML-бомб). Тексты из отчёта выводятся в HTML только как текст, поэтому XSS невозможен.

## Пример вывода

```text
$ junit-lens summary examples/demo-runs/run-08.xml
junit-lens · run-08 · УПАЛО ТЕСТОВ: 5
============================================================
Всего: 51  прошло: 44  упало: 1  ошибок: 4  пропущено: 2
Доля прошедших: 89.8%   Время: 31.60 с
Прошли только после перезапуска: 1
  ↻ tests.test_api::test_rate_limit

Причины падений (2):
  1. [4×] psycopg.OperationalError: OperationalError: could not connect to server at <ip>:<n> after <n> attempts
       - tests.test_orders::test_list_orders
       - tests.test_orders::test_order_details
       - tests.test_orders::test_cancel_order
       … и ещё 1
  2. [1×] AssertionError: AssertionError: expected total <n> got <n> (VAT <n>% applied twice)
       - tests.test_cart::test_total_with_tax
```

```text
$ junit-lens flaky examples/demo-runs
junit-lens · история 8 прогонов · тестов: 51
стабилен: 42  нестабилен: 3  сломан: 0  сломался: 5  починен: 1

Нестабильные тесты (3):
  0.71  FPPFPFPP  tests.test_search::test_suggestions  (падений 3 из 8)
        ↳ TimeoutError: suggestions service did not answer in 750ms
  0.38  PRPPRPPR  tests.test_api::test_rate_limit  (падений 0 из 8)
  0.29  PPFPPPPP  tests.test_checkout::test_order_email  (падений 1 из 8)

Сломались и не чинятся (5):
  PPPPPFFF  tests.test_cart::test_total_with_tax
  ...
```

Остальные примеры лежат в [`examples/`](examples): `summary.txt`, `flaky.txt`, `diff.md`, готовый `report.html`.

## Установка

```bash
git clone https://github.com/mrsolo743-dot/junit-lens.git
cd junit-lens
pip install -e .            # появится команда junit-lens
# или без установки: python -m junit_lens ...
```

## Запуск

```bash
# 1. Получить JUnit XML из своих тестов
pytest --junitxml=reports/junit.xml          # pytest
npx jest --reporters=default --reporters=jest-junit   # Jest (пакет jest-junit)
mvn test                                     # Maven: target/surefire-reports/*.xml

# 2. Сводка (несколько файлов или папка сливаются в один прогон)
junit-lens summary reports/junit.xml
junit-lens summary "target/surefire-reports/*.xml" --top 20

# 3. История: каждый аргумент — прогон. Одна папка — каждый XML/подпапка внутри — прогон
junit-lens flaky history/                    # history/run-01.xml, run-02.xml, …
junit-lens flaky old.xml mid.xml new.xml -f md

# 4. Сравнить два прогона (например, main и ветку PR)
junit-lens diff main.xml pr.xml --fail-on-new

# 5. HTML-отчёт (последний прогон основной, остальные — история)
junit-lens report history/ -o report.html --title "Ночные тесты"

# 6. Слить шарды CI в один файл
junit-lens merge shard-*.xml -o merged.xml

# Демо-данные, чтобы попробовать без своих отчётов
junit-lens demo -o demo-runs && junit-lens report demo-runs -o demo.html
```

### Использование в CI

```yaml
- run: pytest --junitxml=reports/junit.xml
- if: always()
  run: |
    junit-lens summary reports/junit.xml -f github            # аннотации в PR
    junit-lens summary reports/junit.xml -f md >> "$GITHUB_STEP_SUMMARY"
    junit-lens summary reports/junit.xml --max-test-time 10 --min-pass-rate 98
```

Коды выхода: `0` — всё хорошо, `1` — нарушен порог (есть падения, новые падения и т. п.), `2` — ошибка ввода (нет файла, битый XML).

### Справка по командам

| Команда | Что делает | Главные опции |
|---|---|---|
| `summary` | сводка одного прогона | `-f text/json/md/github/html`, `--top`, `--fail-on`, `--min-pass-rate`, `--max-test-time`, `--max-total-time`, `--no-flaky` |
| `flaky` | история и нестабильные тесты | `-f text/json/md`, `--min-runs`, `--min-score`, `--fail-on-flaky` |
| `diff` | сравнение base → head | `-f text/json/md`, `--slower-ratio`, `--slower-min`, `--fail-on-new` |
| `report` | автономный HTML | `-o`, `--title`, `--top` |
| `merge` | слияние XML | `-o`, `--name` |
| `demo` | демо-история | `-o`, `-n`, `--seed` |

## Тесты

```bash
pip install -e ".[dev]"
python -m playwright install chromium   # для браузерных тестов HTML-отчёта (иначе они пропускаются)
python -m pytest
```

75 тестов: парсер (pytest, Jest, Surefire, вложенные сьюты, XML-бомбы), нормализация и кластеры, вердикты истории, diff, пороги, все форматы вывода, экранирование, CLI и коды выхода, а также HTML-отчёт в настоящем Chromium (вкладки, фильтры, сортировка, тема, мобильная ширина, отсутствие ошибок в консоли).

## Структура проекта

```text
junit-lens/
├── junit_lens/
│   ├── model.py        # TestCase, Run, статусы
│   ├── parser.py       # JUnit XML → Run, слияние шардов и ретраев, загрузка истории
│   ├── analyze.py      # нормализация, кластеры, сводка, пороги, история/flaky, diff
│   ├── render.py       # text / Markdown / аннотации GitHub
│   ├── html_report.py  # автономный HTML-отчёт (шаблон + встроенный JSON)
│   ├── writer.py       # Run → JUnit XML (merge)
│   ├── demo.py         # генератор демо-истории
│   └── cli.py          # команды и коды выхода
├── tests/              # pytest + Playwright, fixtures/ с образцами XML
├── examples/           # демо-прогоны и готовые отчёты
├── docs/               # скриншоты
├── .github/workflows/  # CI: тесты на 3.9/3.12/3.13 + junit-lens на собственных тестах
├── ИНСТРУКЦИЯ.md       # проверка и загрузка на GitHub
└── ОБЪЯСНЕНИЕ.md       # как устроен код
```

## Лицензия

MIT — см. [LICENSE](LICENSE).
