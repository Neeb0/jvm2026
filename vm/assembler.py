"""Двухпроходная сборка текстовой программы в JSON версии 2."""

import json
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Union

from .isa import EXTERNAL_NAME, ISA, NAME, VERSION, Op, Operand, import_error, signature_error
from .model import Location, SourcePosition, VMError


@dataclass(frozen=True)
class _Label:
    index: int
    line: int


@dataclass
class _Function:
    params: int
    locals: int
    labels: dict[str, _Label] = field(default_factory=dict)
    body: list[tuple[int, list[str]]] = field(default_factory=list)


def _error(reason, where):
    return VMError("Сборка", reason, where)


def _number(token, where):
    if not re.fullmatch(r"[+-]?[0-9]+", token):
        raise _error(f"ожидается целое число, получено {token!r}", where)
    try:
        return int(token)
    except ValueError:
        raise _error("слишком длинное целое число", where) from None


def _declarations(text, filename):
    """Первый проход. Индекс метки равен числу уже встреченных команд."""
    module = name = None
    functions = {}
    imports = {}
    exports = {}
    lines = text.splitlines()
    for line, raw in enumerate(lines, 1):
        tokens = re.split(r"[;#]", raw, maxsplit=1)[0].split()
        if not tokens:
            continue
        where = Location(module=module, function=name, source=SourcePosition(filename, line))
        first = tokens[0]
        if first == ".module":
            if module is not None:
                raise _error("повторное объявление .module", where)
            if len(tokens) != 2 or not NAME.fullmatch(tokens[1]):
                raise _error("ожидается .module ИМЯ", where)
            module = tokens[1]
        elif module is None:
            raise _error("сначала объявите .module ИМЯ", where)
        elif first in (".import", ".export") and name is not None:
            raise _error(f"{first} разрешена только вне функции", where)
        elif first == ".import":
            if len(tokens) != 3:
                raise _error("ожидается .import МОДУЛЬ.ФУНКЦИЯ ПАРАМЕТРЫ", where)
            symbol = tokens[1]
            params = _number(tokens[2], where)
            reason = import_error(module, symbol, params)
            if reason:
                raise _error(reason, where)
            if symbol in imports:
                raise _error(f"повтор импорта {symbol!r}", where)
            imports[symbol] = params
        elif first == ".export":
            if len(tokens) != 2 or not NAME.fullmatch(tokens[1]):
                raise _error("ожидается .export ФУНКЦИЯ", where)
            symbol = tokens[1]
            if symbol == "main":
                raise _error("нельзя экспортировать main", where)
            if symbol in exports:
                raise _error(f"повтор экспорта {symbol!r}", where)
            exports[symbol] = where
        elif first == ".func":
            if name is not None:
                raise _error("перед новой функцией требуется .end", where)
            if len(tokens) != 4 or not NAME.fullmatch(tokens[1]):
                raise _error("ожидается .func ИМЯ ПАРАМЕТРЫ ЯЧЕЙКИ", where)
            name = tokens[1]
            where = replace(where, function=name)
            if name in functions:
                raise _error(f"повторное объявление функции {name!r}", where)
            params, count = (_number(t, where) for t in tokens[2:])
            reason = signature_error(name, params, count)
            if reason:
                raise _error(reason, where)
            functions[name] = _Function(params, count)
        elif first == ".end":
            if name is None or len(tokens) != 1:
                raise _error("ожидается .end без операндов внутри функции", where)
            fn = functions[name]
            for label, target in fn.labels.items():
                if target.index == len(fn.body):
                    where = replace(where, source=SourcePosition(filename, target.line))
                    raise _error(f"после последней метки {label!r} требуется команда", where)
            if not fn.body:
                raise _error("пустая функция", where)
            name = None
        elif first.startswith("."):
            raise _error(f"неизвестная директива {first!r}", where)
        elif name is None:
            raise _error("команды и метки разрешены только внутри .func", where)
        else:
            fn = functions[name]
            if first.endswith(":"):
                label = first[:-1]
                if not NAME.fullmatch(label):
                    raise _error(f"недопустимое имя метки {label!r}", where)
                if label in fn.labels:
                    original = fn.labels[label].line
                    raise _error(f"повторная метка {label!r}, "
                                 f"первое объявление в строке {original}", where)
                fn.labels[label] = _Label(len(fn.body), line)
                tokens = tokens[1:]
            if tokens:
                fn.body.append((line, tokens))

    end = Location(module=module, function=name, source=SourcePosition(filename, len(lines) + 1))
    if module is None:
        raise _error("отсутствует .module", end)
    if name is not None:
        raise _error("отсутствует .end", end)
    if not functions:
        raise _error("нет объявлений .func", end)
    for symbol, where in exports.items():
        if symbol not in functions:
            raise _error(f"экспорт неизвестной функции {symbol!r}", where)
    return module, functions, imports, list(exports)


def _encode(tokens, fn, functions, where):
    op = Op.__members__.get(tokens[0].upper())
    if op is None:
        raise _error(f"неизвестная инструкция {tokens[0]!r}", where)
    where = replace(where, op=op)
    kind = ISA[op].operand
    count = ISA[op].operand_count
    if len(tokens) != 1 + count:
        raise _error(f"ожидалось операндов {count}, получено {len(tokens) - 1}", where)
    if kind is None:
        return [op.value]

    value = tokens[1]
    if kind is Operand.TARGET:
        if value not in fn.labels:
            raise _error(f"неизвестная метка {value!r} в этой функции", where)
        value = fn.labels[value].index
    elif kind is Operand.FUNCTION:
        if value == "main":
            raise _error("нельзя вызвать main", where)
        # Полное внешнее имя сохраняется в файле до этапа связывания.
        if value not in functions and not EXTERNAL_NAME.fullmatch(value):
            raise _error(f"неизвестная функция {value!r}", where)
    else:
        value = _number(value, where)
        if kind is Operand.LOCAL and not 0 <= value < fn.locals:
            raise _error(f"индекс ячейки {value} вне [0, {fn.locals})", where)
    return [op.value, value]


def assemble(text: str, filename: str = "input.asm") -> dict:
    """Собрать модуль в памяти. Исходный текст не входит в результат."""
    basename = Path(filename).name
    if not basename.isprintable() or not basename.strip():
        raise _error("недопустимое имя исходного файла", Location(filename))
    module, functions, imports, exports = _declarations(text, filename)
    # Второй проход. Теперь известны и последующие метки, и все функции.
    result = {}
    for name, fn in functions.items():
        code, lines = [], []
        for index, (line, tokens) in enumerate(fn.body):
            where = Location(module=module, function=name, index=index,
                             source=SourcePosition(filename, line))
            code.append(_encode(tokens, fn, functions, where))
            lines.append(line)
        result[name] = {
            "params": fn.params, "locals": fn.locals, "code": code,
            "source": {"file": basename, "lines": lines},
        }
    obj = {"version": VERSION, "module": module, "functions": result}
    if imports:
        obj["imports"] = imports
    if exports:
        obj["exports"] = exports
    return obj


def assemble_file(source: Union[str, Path], output: Union[str, Path]) -> None:
    """Заменить результат только после успешной сборки и полной записи."""
    source, output = Path(source), Path(output)
    try:
        text = source.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise _error("файл не найден", Location(str(source))) from None
    except UnicodeDecodeError:
        raise _error("исходный файл должен быть в UTF-8", Location(str(source))) from None
    except OSError as exc:
        raise _error(f"ошибка чтения (код ОС {exc.errno})", Location(str(source))) from None

    data = assemble(text, str(source))
    try:
        if output.exists() and output.samefile(source):
            raise _error("исходный и выходной файлы совпадают", Location(str(output)))
        with TemporaryDirectory(dir=output.parent) as folder:
            temporary = Path(folder) / "result.json"
            with temporary.open("w", encoding="utf-8") as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            temporary.replace(output)
    except OSError as exc:
        raise _error(f"ошибка записи (код ОС {exc.errno})", Location(str(output))) from None
