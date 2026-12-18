# Стековая виртуальная машина на Python

Виртуальная машина исполняет программы из внешних JSON-файлов. Можно запустить готовый
пример или написать программу на ассемблере, собрать её в байткод и проверить в отладчике.

**Для запуска нужен Python 3.9 или новее.** ВМ использует только стандартную библиотеку.
Устанавливать пакеты через `pip` и компилировать саму машину не нужно. Сборка нужна только
для исходников `.asm`. У машины собственная [система команд](docs/format.md#система-команд),
файлы Java `.class` она не поддерживает.

[Быстрый запуск](#запуск-за-минуту) · [Свой код](#сборка-собственной-программы) · [Модули](#связывание-модулей) · [Верификация](#верификация-без-запуска) · [Отладчик](#отладчик) · [Тесты](#автотесты)

## Запуск за минуту

Если проект уже скачан, откройте терминал в папке, где лежат `vm`, `examples` и `tests`.
Чтобы получить проект через Git, выполните

```sh
git clone https://github.com/Neeb0/jvm2026.git
cd jvm2026
```

### macOS и Linux

```sh
python3 --version
python3 -m vm run examples/answer.json
python3 -m vm run examples/sum.json < examples/sum.in
python3 -m vm run examples/min.json < examples/min.in
```

### Windows PowerShell

```powershell
python --version
python -X utf8 -m vm run examples/answer.json
Get-Content examples/sum.in | python -X utf8 -m vm run examples/sum.json
Get-Content examples/min.in | python -X utf8 -m vm run examples/min.json
```

После версии Python появятся три числа, по одному от каждой программы.

```text
42
15
3
```

Первая программа печатает константу. Вторая суммирует числа от 1 до 5.
Третья выбирает меньшее из 8 и 3. Для запуска другой программы достаточно сменить путь к файлу.

## Ввод с клавиатуры

Запустите поиск минимума без перенаправления ввода.

```sh
python3 -m vm run examples/min.json
```

Введите `8`, нажмите Enter, затем введите `3` и снова нажмите Enter. ВМ напечатает `3`.

**Если курсор мигает на пустой строке, программа ждёт число.** В режиме `run` команда
`READ` читает одно целое число с каждой строки без подсказки. Допустимы отрицательные числа.
Для повторного расчёта запустите программу ещё раз.

| Что проверить | Команда | Что ввести | Ответ |
|---|---|---|---:|
| Цикл и переменные | `python3 -m vm run examples/sum.json` | `10` | 55 |
| Условный переход | `python3 -m vm run examples/min.json` | `-4`, затем `8` | -4 |
| Порядок аргументов функции | `python3 -m vm run examples/subtract.json` | Ввод не нужен | 5 |
| Рекурсия | `python3 -m vm run examples/factorial.json` | `6` | 720 |

Дальше команды приведены для macOS и Linux. В PowerShell заменяйте `python3` на
`python -X utf8`. Вместо `< файл` используйте `Get-Content файл |` перед командой.
В примерах с `printf` можно убрать всё до `|` включительно и ввести число вручную.

## Сборка собственной программы

Создайте файл `add.asm` в корне проекта и сохраните его в UTF-8.

```asm
.module add
.func main 0 0
    READ
    READ
    ADD
    PRINT
    HALT
.end
```

Точка входа `main` принимает ноль аргументов и использует ноль локальных ячеек.
Две инструкции `READ` помещают числа на стек. `ADD` снимает оба числа и кладёт
сумму на стек. `PRINT` выводит результат, а `HALT` завершает программу.

Создайте папку для результата сборки, соберите программу и запустите её.

```sh
mkdir -p build
python3 -m vm assemble add.asm -o build/add.json
python3 -m vm verify build/add.json
python3 -m vm run build/add.json
```

В PowerShell для тех же действий выполните

```powershell
New-Item -ItemType Directory -Force build | Out-Null
python -X utf8 -m vm assemble add.asm -o build/add.json
python -X utf8 -m vm verify build/add.json
python -X utf8 -m vm run build/add.json
```

При успешной сборке ассемблер ничего не печатает. Проверка выводит
`Проверка пройдена — add`. Введите `7` и `3` на отдельных строках. Ответ равен `10`.

**Попробуйте изменить программу.** Замените `ADD` на `MUL` в `add.asm`, сохраните
файл и повторите сборку. При тех же входных данных получится `21`.

```sh
python3 -m vm assemble add.asm -o build/add.json && python3 -m vm run build/add.json
```

При ошибке сборки старый JSON остаётся на диске. Оператор `&&` запускает ВМ
только после успешной сборки. Готовый JSON можно выполнять без исходного ASM-файла.

### Метки и циклы

В [программе суммирования](examples/asm/sum.asm) команда `JZ done` выходит из цикла,
а `JMP loop` возвращает управление к проверке условия. На первом проходе ассемблер
запоминает адреса меток, на втором подставляет их в команды перехода.

```sh
mkdir -p build
python3 -m vm assemble examples/asm/sum.asm -o build/sum.json
python3 -m vm run build/sum.json < examples/sum.in
```

Ответ равен `15`. В `build/sum.json` переходы имеют вид `[12, 17]` и `[11, 4]`.
Второе число в каждой паре задаёт индекс инструкции внутри функции, начиная с нуля.

## Функции и рекурсия

В [исходнике факториала](examples/asm/factorial.asm) инструкция `CALL fact` вызывает
функцию, а `RET` возвращает одно значение. Каждый вызов имеет собственные локальные
ячейки и стек операндов. Для демонстрации используйте небольшие неотрицательные числа.

```sh
python3 -m vm run examples/factorial.json < examples/factorial.in
```

В файле ввода записано `5`. Программа печатает `120`. Чтобы ввести своё число,
уберите `< examples/factorial.in`.

## Связывание модулей

[Приложение](examples/modules/app.asm) объявляет `.import math.fact 1`.
[Библиотека](examples/modules/math.asm) открывает доступ к функции через `.export fact`.
Соберите каждый модуль отдельно и передайте оба файла при запуске.

```sh
mkdir -p build
python3 -m vm assemble examples/modules/app.asm -o build/app.json
python3 -m vm assemble examples/modules/math.asm -o build/math.json
python3 -m vm verify build/app.json build/math.json
python3 -m vm run build/app.json build/math.json < examples/factorial.in
```

В PowerShell выполните

```powershell
New-Item -ItemType Directory -Force build | Out-Null
python -X utf8 -m vm assemble examples/modules/app.asm -o build/app.json
python -X utf8 -m vm assemble examples/modules/math.asm -o build/math.json
python -X utf8 -m vm verify build/app.json build/math.json
Get-Content examples/factorial.in | python -X utf8 -m vm run build/app.json build/math.json
```

Ожидаемый результат равен `120`. Компоновщик связывает модули в памяти.
В наборе должна быть ровно одна функция `main`. Порядок файлов произвольный.

Теперь запустите приложение без библиотеки.

```sh
python3 -m vm run build/app.json
```

Компоновщик сообщит, что для вызова `math.fact` в `app.asm:6` отсутствует модуль
`math`. Ошибка возникает до ввода числа. ВМ загружает только те файлы, которые
вы перечислили в команде, даже если библиотека лежит рядом с приложением.

## Верификация без запуска

Команда `verify` проверяет программу без чтения входных данных. Команды `run`
и `debug` автоматически выполняют ту же проверку перед запуском.

```sh
python3 -m vm verify examples/factorial.json
python3 -m vm verify examples/errors/merge.json
python3 -m vm verify examples/errors/partial_store.json
python3 -m vm verify examples/both_stores.json
```

Вторая и третья команды намеренно вызывают ошибки.

| Файл | Что покажет проверка |
|---|---|
| `factorial.json` | Рекурсивная функция проходит проверку |
| `merge.json` | В одну точку приходят пути с разной высотой стека, 0 и 1 |
| `partial_store.json` | Одна ветвь читает ячейку 0 без предварительной записи |
| `both_stores.json` | Обе ветви записывают значение до чтения |

Убедитесь, что исправленная программа работает для обеих ветвей.

```sh
printf '0\n' | python3 -m vm run examples/both_stores.json
printf '5\n' | python3 -m vm run examples/both_stores.json
```

Первый запуск напечатает `7`, второй напечатает `42`.

## Отладчик

Откройте готовую программу. Параметр `--input` передаёт программе число из файла,
поэтому с клавиатуры можно вводить только команды отладчика.

```sh
python3 -m vm debug examples/factorial.json --input examples/factorial.in
```

После приглашения `vm>` вводите команды по одной.

```text
break fact:0
continue
continue
frames
locals
step
stack
delete fact:0
finish
stack
finish
stack
continue
quit
```

| После какой команды | Что видно |
|---|---|
| Второй `continue`, затем `frames` | В соседних кадрах функции `fact` хранятся аргументы 5 и 4 |
| `step`, затем `stack` | Инструкция `LOAD 0` положила на стек число 4 |
| Первый `finish`, затем `stack` | В стеке лежат 5 и 24 перед умножением |
| Второй `finish`, затем `stack` | Функция вернула 120 в `main` |
| Последний `continue` | Программа печатает `120` и завершается |

Команда `list` показывает соседние инструкции, `next` выполняет шаг через вызов
функции, `help` выводит справку. Если убрать `--input examples/factorial.in`,
после первого `continue` отладчик попросит ввести число.

В программе из двух модулей ставьте точку командой `break math.fact:0`.
После [сборки обоих модулей](#связывание-модулей) можно воспроизвести
[готовый сеанс](examples/modules/factorial.dbg).

```sh
python3 -m vm debug build/app.json build/math.json --input examples/factorial.in < examples/modules/factorial.dbg
```

В PowerShell выполните следующую команду

```powershell
Get-Content examples/modules/factorial.dbg | python -X utf8 -m vm debug build/app.json build/math.json --input examples/factorial.in
```

## Диагностика ошибок

Соберите программу, которая делит 42 на введённое число. Сначала передайте ноль.

```sh
mkdir -p build
python3 -m vm assemble examples/errors/division.asm -o build/division.json
printf '0\n' | python3 -m vm run build/division.json
```

ВМ укажет этап, адрес инструкции, строку исходника и причину ошибки.

```text
Исполнение — build/division.json division.main[2] DIV division.asm:5 — деление на ноль
```

Делитель становится известен только во время выполнения. Снова запустите тот же
файл с делителем 3, чтобы получить `14`.

```sh
printf '3\n' | python3 -m vm run build/division.json
```

ВМ печатает ответы в `stdout`, а диагностику и сообщения отладчика в `stderr`.
Код завершения `0` означает успех, `1` означает ошибку программы, `2` означает
неверный вызов командной строки.

## Автотесты

В репозитории есть 88 тестов. Выполните весь набор или запустите отдельно две
проверки взаимодействия модулей.

```sh
python3 -m unittest discover
python3 -m unittest tests.test_integration -v
```

В Windows PowerShell для полного прогона используйте `python -X utf8 -m unittest discover`.
При успехе последняя строка отчёта содержит `OK`. Флаг `-v` показывает имена тестов.

## Если запуск не удался

| Симптом | Что проверить |
|---|---|
| `No module named vm` | Перейдите в корень проекта, где находится папка `vm` |
| Ассемблер не может записать JSON | Создайте выходной каталог и проверьте путь после `-o` |
| После запуска нет ответа | Проверьте, сколько инструкций `READ` выполняет программа. Введите каждое число с новой строки |
| ВМ сообщает об отсутствующем модуле | Перечислите все нужные JSON-файлы после `run`, `verify` или `debug` |

Справка по командам доступна через `python3 -m vm --help`.
В репозитории есть [описание формата и всех 17 инструкций](docs/format.md)
и [примеры программ](examples/).
