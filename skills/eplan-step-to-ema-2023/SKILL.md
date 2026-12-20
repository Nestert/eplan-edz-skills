---
name: eplan-step-to-ema-2023
description: Use when an EPLAN 2023 or Pro Panel part requires a 3D window macro (.ema) from a single-body FreeCAD STEP, including the 3D stage of EDZ generation.
---

# 3D-макрос изделия для EPLAN 2023

**Результат** — оконный макрос конкретного артикула с представлением «3D-монтажная компоновка», исходный STEP и запись о преобразовании. Один STEP рядом с EDZ эту задачу не завершает.

1. Примени `$create-single-object-stp` из установленного каталога навыков. Построй или нормализуй модель точного исполнения. Сверь с чертежом Ш × В × Г, ориентацию относительно монтажной плоскости, отверстия, выступы и сторону подключения. Сохрани скрипт FreeCAD, FCStd и STEP. Зафиксируй упрощения. Проверь валидность тела и габариты после обратного чтения STEP.
2. Запусти `python3 "<каталог create-single-object-stp>/scripts/check_single_object_step.py" "<изделие>_single_object.stp"`. Требуются PRODUCT = 1, MANIFOLD_SOLID_BREP = 1, NEXT_ASSEMBLY_USAGE_OCCURRENCE = 0. Проверь FILE_SCHEMA в заголовке. Для EPLAN 2023 экспортируй AP214 (обычно AUTOMOTIVE_DESIGN) либо AP203 (CONFIG_CONTROL_DESIGN). При AP242 переэкспортируй модель и повтори проверку. [Импорт STEP в EPLAN 2023](https://www.eplan.help/en-us/Infoportal/Content/Plattform/2023/Content/htm/cabinetgui_h_3dgrafikimportieren.htm).
3. Используй доступную Windows-среду с Pro Panel 2023. При доступе к лицензированному offline API запусти [convert-step.ps1](scripts/convert-step.ps1) рядом с [ConvertStep.cs](scripts/ConvertStep.cs). Скрипт компилируется по установленным DLL. Это отдельное приложение для Windows PowerShell 5.1 x64. Для проекта укажи отдельный закрытый тестовый .elk. Укажи фактические каталоги установки платформы (DLL) и продукта (w3u.exe), новый путь результата и существующую папку. Пример вызова с переменными путей:

   ```powershell
   .\convert-step.ps1 -PlatformBin $platformBin -ProductBin $productBin -Project $testProject -Step $step -OutputEma $newEma
   ```

   [Метод GenerateMacrosFrom3DData в API 2023](https://www.eplan.help/en-us/infoportal/content/api/2023/Eplan.EplApi.HEServicesu~Eplan.EplApi.HEServices.Masterdata~GenerateMacrosFrom3DData.html) пишет в каталог макросов. Помощник использует случайное временное имя, копирует готовый EMA в папку изделия и записывает хеши SHA-256 STEP и EMA в соседний JSON. Этот маршрут не назначает индивидуальные монтажные привязки. Недостающие привязки добавь в Pro Panel.
4. Без API используй штатную команду **Macros from 3D files**. Для точной настройки открой проект и пространство монтажа, выполни **File → Import → Project data → Layout space → STEP**. Проверь ориентацию, задай placement area и handle относительно рейки или панели. Через **Master data → Macros → Create** сохрани выбранное тело в .ema, представление **3D mounting layout**, вариант A. Для GUI также запиши версии, имена файлов, дату и SHA-256 входа и результата. После правки макроса обнови хеш и зафиксируй правку. [Создание макросов в 2023](https://www.eplan.help/en-us/Infoportal/Content/Plattform/2023/Content/htm/cabinetgui_h_3dmakroerstellen.htm).
   Выполни в PowerShell после сохранения окончательного макроса из указанного STEP. В дальнейших командах передавай этот файл через `--receipt`:

   ```powershell
   [ordered]@{
       stepSHA256 = (Get-FileHash -LiteralPath $step -Algorithm SHA256).Hash
       emaSHA256 = (Get-FileHash -LiteralPath $newEma -Algorithm SHA256).Hash
       method = 'EPLAN Pro Panel 2023 GUI'
       utc = [datetime]::UtcNow.ToString('o')
   } | ConvertTo-Json | Out-File -LiteralPath "$newEma.json" -Encoding utf8 -NoClobber
   ```

5. При отсутствии доступа к Pro Panel и ранее созданного EMA из того же STEP сохрани готовый STEP, FCStd, карточку, инструкцию и конкретную команду для Windows. Укажи статус «ожидает преобразования STEP в EMA». При получении EMA сверь происхождение и хеши, продолжи сборку автоматически. Заводской макрос можно использовать для сравнения или как отдельно согласованную замену.
6. Для EDZ изделия с подключениями всегда подготовь 3D-выводы одновременно с моделью. В монтажной ориентации для каждого ввода определи обозначение, разъём, XYZ в мм от заднего нижнего левого угла и направление наружу. Учитывай поворот и смещение STEP при преобразовании в EMA. Передай эти данные для terminalPosition в шаблоне *.connectionpoints.xml по разделу «Обязательные 3D-выводы Pro Panel» навыка `$eplan-edz-2023`. Сверь точки с итоговой геометрией и укажи расчётные координаты в мемо.
7. Передай фактический EMA и его хеш в `$eplan-edz-2023`. В Pro Panel проверь размещение именно из карточки в пустом пространстве монтажа, габариты, направление, привязку и доступ к клеммам. Запиши результат в мемо. Если проверка не проведена, оставь её открытой.

8. Для рейки сверь высоту защёлки, точку захвата, зазоры и монтажную поверхность. Для двери совмести плоскость посадки в EMA с поверхностью двери. С 3D-макросом EPLAN не использует поле глубины установки для посадки. Проверь выступание с обеих сторон. Передай чертёж выреза и крепежа для шаблона сверления. Для сравнения с координатами выводов учти смещение шаблона. Разделяй паспортные размеры корпуса и полный габарит с выступами. Зафиксируй расхождения. Не изменяй размеры для обхода проверки.
