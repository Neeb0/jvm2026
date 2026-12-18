"""Связывание независимо загруженных модулей в памяти."""

from dataclasses import replace
from typing import Iterable

from .isa import Op
from .model import Location, Module, Program, VMError, function_key


def _error(reason, where):
    return VMError("Связывание", reason, where)


def _resolve(modules, symbol, params, where):
    owner, name = symbol.split(".")
    library = modules.get(owner)
    if library is None:
        raise _error(f"отсутствует модуль {owner!r} для импорта {symbol}", where)
    target = library.functions.get(name)
    if target is None:
        raise _error(f"функция {symbol} не найдена", where)
    if name not in library.exports:
        raise _error(f"функция {symbol} не экспортируется", where)
    if target.params != params:
        raise _error(f"несовместимая сигнатура {symbol}, импорт ожидает {params}, "
                     f"функция принимает {target.params}", where)
    return owner, name


def _bind(fn, obj, modules, entry, keys):
    """Заменить только операнды CALL. Адреса переходов остаются локальными."""
    for index, instruction in enumerate(fn.code):
        if instruction.op is not Op.CALL:
            yield instruction
            continue
        symbol = instruction.operand
        if symbol not in keys:
            where = Location(obj.path, obj.name, fn.name, index, Op.CALL, instruction.source)
            if symbol not in obj.imports:
                raise _error(f"внешний вызов {symbol!r} требует связывания, "
                             "отсутствует явный импорт", where)
            owner, name = _resolve(modules, symbol, obj.imports[symbol], where)
            keys[symbol] = function_key(entry, owner, name)
        yield replace(instruction, operand=keys[symbol])


def link(objects: Iterable[Module]) -> Program:
    """Собрать определения всех модулей, затем разрешить вызовы без обхода по цепочке CALL."""
    modules = {}
    entry = None
    for obj in objects:
        where = Location(obj.path, obj.name)
        if obj.name in modules:
            raise _error(f"повтор модуля {obj.name!r}", where)
        modules[obj.name] = obj
        if "main" in obj.functions:
            if entry is not None:
                raise _error(f"две точки входа — {entry.name}.main и {obj.name}.main", where)
            entry = obj
    if entry is None:
        first = next(iter(modules.values()), None)
        where = Location(first.path, first.name) if first else Location()
        raise _error("отсутствует точка входа main", where)

    functions = {}
    for owner in sorted(modules):
        obj = modules[owner]
        # Локальные вызовы доступны и для закрытых функций своего модуля.
        keys = {name: function_key(entry.name, owner, name) for name in obj.functions}
        for name, fn in obj.functions.items():
            code = tuple(_bind(fn, obj, modules, entry.name, keys))
            functions[keys[name]] = replace(fn, code=code, module=owner, path=obj.path)

        # Невостребованные объявления тоже входят в контракт модуля.
        for symbol, params in obj.imports.items():
            if symbol not in keys:
                _resolve(modules, symbol, params, Location(obj.path, owner))
    return Program(entry.name, functions, entry.path)
