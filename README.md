# EPLAN EDZ Skills

Подготовка EDZ для EPLAN 2023 по артикулу или ссылке. На машине сборки можно обойтись Python без EPLAN, Pro Panel, FreeCAD и установки навыков в конкретный клиент. Результат автономной проверки — комплект для испытания. Совместимость с конкретной базой подтверждает отдельная проверка в EPLAN.

## Как дать задачу другой модели

Скачайте ZIP репозитория или клонируйте его. Откройте распакованную папку в агенте с доступом к файлам и запуску Python. Если клиент не подхватывает AGENTS.md автоматически, передайте ему запрос вместе с папкой.

> Прочитай AGENTS.md и skills/eplan-edz-2023/SKILL.md. Собери EDZ по ссылке на изделие. Используй автономный маршрут, проверь архив с профилем выпуска и приложи паспорт и мемо. Отметь упрощения и непроверенные испытания.

В обычном чате без исполнения кода модель сможет подготовить исходники и команды. Для сборки понадобится среда с запуском Python. Для установки в клиент навыков по желанию скопируйте все три каталога из `skills/` рядом друг с другом. Сохраните XML-шаблоны и соседние модули. Сначала сравните существующие версии.

## Минимум для каждого шага

| Задача | Что потребуется |
|---|---|
| [Карточка, функции, шаблон точек](skills/eplan-edz-2023/SKILL.md), проверка XML, сравнение экспорта | Python 3.9+ со стандартными модулями |
| [Подсчёт объектов STEP](skills/create-single-object-stp/SKILL.md) | Только Python |
| Упаковка и проверка EDZ с готовыми EMA, STEP и записью преобразования | Python и один обработчик 7z. Подойдёт bsdtar, совместимый tar.exe в Windows либо py7zr |
| Новая односторонняя схема простого модуля | Pillow |
| [Новый экспериментальный 3D EMA](skills/eplan-step-to-ema-2023/SKILL.md) из STEP или габаритов | cadquery-ocp-novtk и Pillow |
| Редактируемый FCStd | FreeCAD только для этого формата |
| Штатное преобразование, экспорт связанных записей, приёмка | Соответствующая среда EPLAN. Для автоматизации штатного преобразования через PowerShell требуется лицензированный Offline API |

## Пример с нуля

Проверенная конфигурация полного примера использует CPython 3.12. Нужна сеть для первой загрузки пакетов или локальные колёса. Если среда уже настроена, пропустите установку. На macOS и Linux из корня репозитория выполните

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

В Windows PowerShell можно обойтись без активации. В следующих командах используйте `.\.venv\Scripts\python.exe` вместо `python`.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Учебный модуль DEMO.M2 имеет два расчётных вывода и четыре варианта схемы. В этом примере явно выбран габаритный параллелепипед 24 × 80 × 60 мм. Команды рассчитаны на новую папку результата.

```sh
python skills/eplan-edz-2023/scripts/edz.py prepare skills/eplan-edz-2023/examples/module.json outputs/demo/card
python skills/eplan-step-to-ema-2023/scripts/offline.py skills/eplan-edz-2023/examples/module.json outputs/demo/model.ema --envelope outputs/demo/model.stp
python skills/create-single-object-stp/scripts/check_single_object_step.py outputs/demo/model.stp
python skills/eplan-edz-2023/scripts/box.py skills/eplan-edz-2023/examples/module.json outputs/demo/schematic.ema
python skills/eplan-edz-2023/scripts/edz.py build outputs/demo/card/part.xml outputs/demo/card/manufacturer.xml outputs/demo/model.ema outputs/demo/demo.edz --step outputs/demo/model.stp --receipt outputs/demo/model.ema.json --points outputs/demo/card/pattern.connectionpoints.xml --schematic outputs/demo/schematic.ema
python skills/eplan-edz-2023/scripts/edz.py check outputs/demo/demo.edz --spec outputs/demo/card/release.json --expect-ema outputs/demo/model.ema --passport outputs/demo/acceptance.md
```

Для настоящего изделия замените [учебные данные](skills/eplan-edz-2023/examples/module.json) по [описанию карточки](skills/eplan-edz-2023/references/card.md). Для готовой модели используйте `--step путь/к/модели.stp` вместо `--envelope` и передайте этот же STEP в `build`. Пример не определяет тип прибора, расположение выводов или способ крепления по ссылке. Их устанавливает агент по документации.

## Границы применения

- `box.py` формирует варианты A–D только для простого чёрного ящика с одной стороной подключения. Датчики и выключатели требуют [УГО по заводской схеме](skills/eplan-edz-2023/SKILL.md#уго-датчиков-и-выключателей). Не подменяйте контакты рамкой.
- `offline.py` использует собственную запись PXF 1.23. Проверьте ориентацию, размеры, крепления, все точки и направление выхода. Макросы требуют испытаний в EPLAN. Хеши подтверждают соответствие файлов записи преобразования.
- `prepare` создаёт XML и [профиль выпуска](skills/eplan-edz-2023/references/release.md). `build` задаёт размер свойств «По слою» в копии схемы. `check` с профилем проверяет готовый архив. Для сверления, принадлежностей и других связанных записей сохраните подготовленный комплект для [штатного экспорта](skills/eplan-edz-2023/references/native.md). Сравните обратный экспорт через `edz.py compare card roundtrip.xml`.
- Для проверки репозитория запустите `python -m unittest discover -s tests -v`. Без пакетов 3D интеграционный тест пропускается. По умолчанию используются синтетические данные. Для дополнительной проверки можно задать `EPLAN_TEST_ARCHIVE` с путём к ZIP Phoenix Contact, содержащему `3273110.edz` в корне.
