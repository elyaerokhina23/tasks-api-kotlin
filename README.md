# Tasks API: автоматизация API-тестирования в CI

Проект демонстрирует автоматизированное тестирование REST API на Kotlin с использованием Postman и Newman, интеграцию тестов в GitHub Actions, сбор метрик покрытия и стабильности, а также формирование отчётов Allure.

## Технологии

| Инструмент | Назначение |
| --- | --- |
| Kotlin 1.9 / JDK 17 | Реализация REST API |
| Maven | Сборка приложения |
| Postman | HTTP-запросы и автоматизированные проверки |
| Newman 6.2.1 / Node.js 22 | Запуск коллекции из командной строки |
| GitHub Actions | Непрерывная интеграция |
| JaCoCo 0.8.12 | Измерение покрытия JVM-кода |
| Allure Report 2.32.0 | Визуализация результатов тестирования |
| Python 3 | Обработка отчётов и расчёт метрик |

## Архитектура

```text
Kotlin API <- HTTP requests -> Postman / Newman
                                    |
GitHub Actions -> Build -> Test -> Reports -> Artifacts
                                    |
                                    +-> JaCoCo: code coverage
                                    +-> Metrics: test stability
                                    +-> Allure: test report
```

Сервис работает на HTTP-сервере JDK. Данные хранятся в памяти и сбрасываются при перезапуске приложения. Node.js используется только для запуска инструментов тестирования и отчётности.

## API

Базовый адрес: `http://127.0.0.1:3000`.

| Метод | Эндпоинт | Описание | Коды ответа |
| --- | --- | --- | --- |
| GET | `/tasks` | Получение списка задач | 200 |
| POST | `/tasks` | Создание задачи | 201, 400 |
| GET | `/tasks/{id}` | Получение задачи по ID | 200, 404 |
| DELETE | `/tasks/{id}` | Удаление задачи | 204, 404 |

Пример тела запроса `POST /tasks`:

```json
{
  "title": "Learn API testing"
}
```

## Тестовые сценарии

| № | Сценарий | HTTP-статус | Проверки |
| --- | --- | --- | ---: |
| 1 | Получение списка задач | 200 | 3 |
| 2 | Создание задачи | 201 | 4 |
| 3 | Получение созданной задачи | 200 | 3 |
| 4 | Создание задачи с невалидным title | 400 | 2 |
| 5 | Получение несуществующей задачи | 404 | 2 |
| 6 | Отправка некорректного JSON | 400 | 2 |
| 7 | Удаление созданной задачи | 204 | 2 |
| 8 | Проверка удаления | 404 | 2 |
| | **Итого за итерацию** | | **20** |

Сценарии используют подход Data-Driven Testing: три набора входных данных находятся в `data/cases.json`. Проверяются обычные строки, Unicode, специальные символы, отсутствующий, пустой и числовой `title`.

Жизненный цикл тестовых данных: `Setup -> Create -> Read -> Negative tests -> Delete -> Verify cleanup`.

Локальные переменные Postman передают ID и ожидаемое значение между запросами. В начале итерации ID сбрасывается, в конце созданная задача удаляется. Каждый независимый прогон выполняется на новой JVM.

План одного запуска CI: 8 запросов x 3 набора данных x 3 прогона = **72 запроса**; 20 проверок x 3 x 3 = **180 проверок**.

## Локальный запуск

### Требования

- JDK 17, Maven 3.9+, IntelliJ IDEA;
- Node.js 22, Python 3, Bash, curl (для полного прогона);
- Postman Desktop (для запуска через графический интерфейс).

### Запуск API

В IntelliJ IDEA: `File -> Open` -> открыть каталог с `pom.xml` -> выбрать JDK 17 -> запустить `main()` в `src/main/kotlin/Main.kt`.

Альтернативный запуск из терминала:

```bash
mvn -B clean package
java -jar target/tasks-api.jar
```

Проверка доступности: `curl http://127.0.0.1:3000/tasks`.

### Запуск тестов Postman / Newman

В Postman: `Import` -> `tasks.postman_collection.json` -> открыть коллекцию -> `Run collection` -> выбрать `data/cases.json` и 3 итерации. API должен быть запущен. Для корректного выполнения зависимых запросов запускается вся коллекция.

Запуск через Newman из корня проекта при работающем API:

```bash
npm install --no-audit --no-fund
npx newman run tasks.postman_collection.json -d data/cases.json -n 3
```

### Полный прогон с отчётностью

Остановить ранее запущенный API (порт 3000 должен быть свободен). Скрипт самостоятельно запускает сервер и завершает его после каждого прогона.

```bash
mvn -B clean package
npm install --no-audit --no-fund
bash scripts/run-ci.sh
```

Просмотр Allure: `./node_modules/.bin/allure open allure-report`.

## CI/CD

Workflow: [`.github/workflows/api.yml`](.github/workflows/api.yml).

Триггеры: `push`, `pull_request`, `workflow_dispatch`.

```text
Checkout -> Setup Java / Node.js -> Build Kotlin API
    -> Install tools -> Restore Allure history
    -> Run Newman (3 independent runs)
    -> Generate JaCoCo / metrics / Allure
    -> Save history -> Upload artifacts
```

Пайплайн включает проверку готовности сервера, таймауты запросов и скриптов, сбор покрытия с помощью Java Agent, очистку процессов и обработку ненулевых кодов завершения. Отчёты сохраняются и при неуспешном выполнении тестов, если этап отчётности успел завершиться. Срок хранения артефактов — 14 дней.

Просмотр результатов: `GitHub -> Actions -> API tests - Kotlin, Newman, Allure -> Run -> Summary / Artifacts -> quality-reports`.

## Метрики качества

| Метрика | Метод расчёта |
| --- | --- |
| Pass rate | Успешные проверки / запланированные проверки |
| Стабильность прогонов | Успешные независимые прогоны / запланированные прогоны |
| Стабильность проверок | Проверки, успешные во всех повторах |
| Mixed outcomes | Проверки с различающимися исходами (pass и non-pass) |
| API coverage | Операции с фактическим HTTP-ответом / 4 документированные операции |
| Code coverage | Покрытие строк, ветвей, инструкций и методов по JaCoCo |
| Response time | Среднее и p95 времени HTTP-ответов |

Отсутствующие результаты не считаются успешными. JaCoCo измеряет покрытие серверного Kotlin-кода, а не только количество вызванных эндпоинтов. Три повтора позволяют выявить нестабильные исходы, но не гарантируют отсутствие flaky-тестов.

## Отчётность

| Файл / каталог | Содержание |
| --- | --- |
| `reports/SUMMARY.md` | Сводка метрик (также в GitHub Actions Summary) |
| `reports/metrics.json` | Машиночитаемые показатели |
| `reports/coverage/index.html` | JaCoCo HTML-отчёт |
| `allure-report/` | Allure dashboard |
| `reports/allure-single/index.html` | Однофайловый Allure-отчёт (если сформирован) |
| `allure-results/` | Результаты для генерации Allure |
| `reports/newman-*.json` | Исходные результаты Newman |
| `reports/junit-*.xml` | Отчёты JUnit XML |

Скрипт `scripts/report.py` преобразует результаты Newman в формат Allure. Повторные выполнения одной проверки с одинаковыми параметрами отображаются как retries; суммарные исходы всех повторов доступны в `metrics.json`. История между запусками сохраняется через Actions Cache при наличии предыдущих данных.

После скачивания артефакта можно открыть однофайловый Allure-отчёт в браузере. Для стандартного отчёта запустить локальный HTTP-сервер из каталога `allure-report`:

```bash
python3 -m http.server 8765
```

Адрес отчёта: `http://localhost:8765`.

## Структура репозитория

```text
tasks-api-kotlin/
|-- .github/workflows/api.yml
|-- data/
|   |-- cases.json
|   `-- manifest.json
|-- scripts/
|   |-- run-ci.sh
|   |-- report.py
|   `-- verify-local.mjs
|-- src/main/kotlin/
|   |-- Main.kt
|   `-- Json.kt
|-- tasks.postman_collection.json
|-- pom.xml
|-- package.json
|-- .gitignore
|-- VERIFICATION.md
`-- README.md
```

## Статус проверки и ограничения

Результаты независимой локальной проверки описаны в [VERIFICATION.md](VERIFICATION.md). Фактические показатели Newman, JaCoCo и Allure определяются при запуске CI; плановое количество проверок не является подтверждением успешного облачного прогона.

Сервис предназначен для демонстрации API-тестирования; база данных, авторизация и нагрузочное тестирование не входят в область проекта. Версии прямых зависимостей закреплены, npm lock-файл пока отсутствует. При подключении авторизации секреты следует передавать через защищённые переменные CI и исключать из публикуемых отчётов.
