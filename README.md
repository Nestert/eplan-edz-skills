# EPLAN EDZ Skills

Три навыка для Codex помогают подготовить изделие для EPLAN Electric P8 и Pro Panel 2023 по артикулу или ссылке на каталог производителя.

| Навык | Что делает |
| --- | --- |
| [eplan-edz-2023](skills/eplan-edz-2023/SKILL.md) | Подготовка карточки, схемы подключения, шаблона 3D-выводов, сборка и проверка EDZ |
| [eplan-step-to-ema-2023](skills/eplan-step-to-ema-2023/SKILL.md) | Преобразование STEP в монтажный EMA через Pro Panel, контроль SHA-256 |
| [create-single-object-stp](skills/create-single-object-stp/SKILL.md) | Построение однотельной модели в FreeCAD и проверка структуры STEP |

## Установка

Клонируйте репозиторий и скопируйте три каталога из `skills/` в `~/.codex/skills/` или в каталог `skills` внутри вашего `CODEX_HOME`. Если навыки уже установлены, сначала сравните версии и сохраните локальные изменения.

```sh
git clone https://github.com/Nestert/eplan-edz-skills.git
cd eplan-edz-skills
```

Для macOS и Linux можно подключить навыки ссылками. Команды пропускают существующие установки.

```sh
target="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$target"
for dir in "$PWD"/skills/*; do
  dest="$target/${dir##*/}"
  if [ ! -e "$dest" ] && [ ! -L "$dest" ]; then
    ln -s "$dir" "$dest"
  fi
done
```

## Пример запроса

> Примени `$eplan-edz-2023`. Подготовь EDZ для СТЭЗ.64111101. Сверь распиновку с паспортом, собери схему, 3D-макрос и шаблон подключений. Отметь расчётные размеры и проверки, которые требуют Pro Panel.

## Зависимости и проверка

- Для упаковки нужны Python 3.9+ и bsdtar с поддержкой 7zip. Для тестов команда `bsdtar` должна быть доступна в PATH.
- Для построения геометрии нужен FreeCAD.
- Для штатного преобразования STEP в EMA нужен EPLAN Pro Panel 2023 на Windows. Скрипт автоматизации требует лицензированный Offline API и Windows PowerShell 5.1 x64. В инструкции описан и ручной способ.

```sh
python3 -m unittest discover -s tests -v
python3 skills/eplan-edz-2023/scripts/edz.py --help
```

По умолчанию тесты создают синтетический пакет во временной папке. Для проверки с собственным экземпляром архива Phoenix Contact задайте переменную окружения `EPLAN_TEST_ARCHIVE` с путём к ZIP, содержащему `3273110.edz` в корне.

Упаковщик принимает подготовленные ресурсы. Структурная проверка EDZ не подтверждает корректность размещения и трассировки. Перед применением импортируйте пакет в тестовую базу и проверьте изделие в EPLAN по [инструкции приёмки](skills/eplan-edz-2023/references/native.md).
