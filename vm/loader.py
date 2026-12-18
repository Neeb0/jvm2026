"""Разбор и полная проверка внешнего файла перед исполнением."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Optional, Union

from .isa import (EXTERNAL_NAME, ISA, NAME, RESERVED_V1, VERSION, Op, Operand,
                  import_error, signature_error)
from .linker import link
from .model import Function, Instruction, Location, Module, Program, SourcePosition, VMError


def _error(reason, where):
    return VMError("Загрузка", reason, where)


class _DuplicateKey(ValueError):
    pass


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKey(f"повтор поля {key!r}")
        result[key] = value
    return result


def _object(value, required, where, optional=()):
    if not isinstance(value, dict):
        raise _error("ожидается объект JSON", where)
    missing = required - value.keys()
    if missing:
        raise _error(f"отсутствует поле {min(missing)!r}", where)
    extra = value.keys() - required - set(optional)
    if extra:
        raise _error(f"неизвестное поле {min(extra)!r}", where)


def _instruction(row, local_count, length, where, version, functions):
    if not isinstance(row, list) or not row:
        raise _error("ожидается непустой массив инструкции", where)
    code = row[0]
    # В Python bool наследует int. В формате программы они различаются.
    if type(code) is not int:
        raise _error("код операции должен быть целым числом", where)
    if version == 1 and code in RESERVED_V1:
        raise _error(f"код {RESERVED_V1[code]} зарезервирован в версии 1", where)
    if code not in ISA:
        raise _error(f"неизвестный код операции {code}", where)
    op = Op(code)
    where = replace(where, op=op)
    kind = ISA[op].operand
    count = ISA[op].operand_count
    if len(row) != 1 + count:
        raise _error(f"ожидалось операндов {count}, получено {len(row) - 1}", where)
    if kind is None:
        return Instruction(op, source=where.source)
    value = row[1]
    if kind is Operand.FUNCTION:
        if isinstance(value, str) and EXTERNAL_NAME.fullmatch(value):
            return Instruction(op, value, where.source)
        if not isinstance(value, str) or not NAME.fullmatch(value):
            raise _error("ожидается имя функции", where)
        if value == "main":
            raise _error("нельзя вызвать main", where)
        if value not in functions:
            raise _error(f"неизвестная функция {value!r}", where)
        return Instruction(op, value, where.source)
    if type(value) is not int:
        raise _error("операнд должен быть целым числом", where)
    if kind is Operand.LOCAL and not 0 <= value < local_count:
        raise _error(f"индекс ячейки {value} вне [0, {local_count})", where)
    if kind is Operand.TARGET and not 0 <= value < length:
        raise _error(f"адрес перехода {value} вне [0, {length})", where)
    return Instruction(op, value, where.source)


def _positions(source, length, where):
    _object(source, {"file", "lines"}, where)
    file, lines = source["file"], source["lines"]
    if not isinstance(file, str) or not file.isprintable() or not file.strip():
        raise _error("source.file должен содержать имя исходного файла", where)
    if not isinstance(lines, list) or len(lines) != length:
        raise _error("source.lines должен содержать по номеру строки на команду", where)
    for i, line in enumerate(lines):
        if type(line) is not int or line < 1:
            raise _error("номер строки должен быть положительным целым", replace(where, index=i))
    return [SourcePosition(file, line) for line in lines]


def _function(data, where, version, functions):
    fields = {"locals", "code"}
    if version == 2:
        fields.add("params")
    _object(data, fields, where, optional=("source",) if version == 2 else ())
    count = data["locals"]
    params = data.get("params", 0)
    reason = signature_error(where.function, params, count)
    if reason:
        raise _error(reason, where)
    rows = data["code"]
    if not isinstance(rows, list) or not rows:
        raise _error("code должен быть непустым массивом", where)
    positions = _positions(data["source"], len(rows), where) if "source" in data else None
    code = tuple(
        _instruction(row, count, len(rows),
                     replace(where, index=i, source=positions[i] if positions else None),
                     version, functions)
        for i, row in enumerate(rows)
    )
    return Function(where.function, count, code, params)


def _symbols(data, functions, where):
    imports = data.get("imports", {})
    if not isinstance(imports, dict):
        raise _error("imports должен быть объектом", where)
    for symbol, params in imports.items():
        reason = import_error(where.module, symbol, params)
        if reason:
            raise _error(reason, where)
    exports = data.get("exports", [])
    if not isinstance(exports, list):
        raise _error("exports должен быть массивом", where)
    seen = set()
    for name in exports:
        if not isinstance(name, str) or not NAME.fullmatch(name):
            raise _error("ожидается локальное имя экспортируемой функции", where)
        if name == "main":
            raise _error("нельзя экспортировать main", where)
        if name not in functions:
            raise _error(f"экспорт неизвестной функции {name!r}", where)
        if name in seen:
            raise _error(f"повтор экспорта {name!r}", where)
        seen.add(name)
    return imports, frozenset(seen)


def parse_module(text: str, path: Optional[str] = None) -> Module:
    """Проверить структуру объекта, оставив внешние ссылки символическими."""
    where = Location(path)
    try:
        data = json.loads(text, object_pairs_hook=_unique_object)
    except json.JSONDecodeError as exc:
        raise _error(f"ошибка JSON, строка {exc.lineno}, столбец {exc.colno}", where) from None
    except RecursionError:
        raise _error("слишком глубокая вложенность JSON", where) from None
    except _DuplicateKey as exc:
        raise _error(str(exc), where) from None
    except ValueError:
        raise _error("слишком длинное число", where) from None

    if isinstance(data, dict):
        module = data.get("module")
        if isinstance(module, str) and NAME.fullmatch(module):
            where = replace(where, module=module)
    optional = ("imports", "exports") if isinstance(data, dict) and data.get("version") == 2 else ()
    _object(data, {"version", "module", "functions"}, where, optional)
    version = data["version"]
    if type(version) is not int or version not in (1, VERSION):
        raise _error(f"неизвестная версия формата, ожидается 1 или {VERSION}", where)
    if where.module is None:
        raise _error("недопустимое имя модуля", where)
    functions = data["functions"]
    if version == 1:
        _object(functions, {"main"}, where)
    elif not isinstance(functions, dict) or not functions:
        raise _error("ожидается непустой объект functions", where)
    parsed = {}
    for name, body in functions.items():
        if not NAME.fullmatch(name):
            raise _error(f"недопустимое имя функции {name!r}", where)
        parsed[name] = _function(body, replace(where, function=name), version, functions)
    imports, exports = _symbols(data, parsed, where)
    return Module(where.module, parsed, imports, exports, path)


def parse(text: str, path: Optional[str] = None) -> Program:
    return link([parse_module(text, path)])


def load_module(path: Union[str, Path]) -> Module:
    where = Location(str(path))
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise _error("файл не найден", where) from None
    except UnicodeDecodeError:
        raise _error("файл должен быть в UTF-8", where) from None
    except OSError as exc:
        raise _error(f"не удалось прочитать файл (код ОС {exc.errno})", where) from None
    return parse_module(text, str(path))


def load(path: Union[str, Path], *libraries: Union[str, Path]) -> Program:
    return link(load_module(item) for item in (path, *libraries))
