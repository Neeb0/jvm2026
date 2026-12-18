"""Командный интерфейс отладчика. Вывод ВМ остаётся в отдельном потоке."""

import re
from dataclasses import replace
from typing import TextIO

from .debugger import Debugger
from .isa import EXTERNAL_NAME, NAME
from .machine import Machine
from .model import VMError, function_key


HELP = """step — одна инструкция, continue — до точки останова или HALT
next (step over) — шаг через вызов, finish (step out) — выйти из текущего кадра
list — соседние инструкции, > — текущая, * — точка останова
break [функция:]индекс — поставить точку, delete [функция:]индекс — удалить
В библиотеке укажите полное имя, например break math.fact:0
breakpoints — список точек, where — текущая команда
stack — стек, locals — ячейки, frames — все кадры
help — справка, quit — выйти"""


def _address(text, machine):
    match = re.fullmatch(rf"(?:({NAME.pattern}|{EXTERNAL_NAME.pattern}):)?([0-9]+)", text)
    if not match:
        raise ValueError("ожидается адрес вида 3 или fact:3")
    try:
        index = int(match[2])
    except ValueError:
        raise ValueError("слишком длинный индекс") from None
    name = match[1] or machine.current_key
    if "." in name:
        name = function_key(machine.program.module, *name.split("."))
    return name, index


def _values(values):
    def display(value):
        if value is None:
            return "?"
        try:
            return str(value)
        except ValueError:
            return f"<целое, битов {value.bit_length()}>"

    return "[" + ", ".join(map(display, values)) + "]"


def _instruction_text(instruction):
    name = instruction.op.name
    return name if instruction.operand is None else f"{name} {instruction.operand}"


def _listing(debugger):
    machine = debugger.machine
    loc = machine.location()
    key = machine.current_key
    code = machine.program.functions[key].code
    points = set(debugger.breakpoints)
    lines = [f"{loc.module}.{loc.function}"]
    for i in range(max(0, loc.index - 3), min(len(code), loc.index + 4)):
        current = ">" if i == loc.index else " "
        point = "*" if (key, i) in points else " "
        source = f"  {code[i].source}" if code[i].source else ""
        lines.append(f"{current}{point} {i:4}  {_instruction_text(code[i])}{source}")
    return "\n".join(lines)


def _where(machine):
    loc = machine.location()
    if machine.halted:
        return f"Программа завершена — {loc}"
    if loc.op is None:
        return str(loc)
    instruction = machine.program.functions[machine.current_key].code[loc.index]
    address = replace(loc, op=None, source=None)
    source = f" {loc.source}" if loc.source else ""
    return f"{address} {_instruction_text(instruction)}{source}"


def _command(debugger, words):
    machine = debugger.machine
    if words == ["step", "over"]:
        words = ["next"]
    elif words == ["step", "out"]:
        words = ["finish"]
    name = words[0]
    if name in ("break", "delete"):
        if len(words) != 2:
            raise ValueError(f"команда {name} требует один адрес")
        function, index = _address(words[1], machine)
        if name == "break":
            debugger.add_breakpoint(function, index)
            return f"Точка установлена — {function}:{index}"
        debugger.remove_breakpoint(function, index)
        return f"Точка удалена — {function}:{index}"
    if len(words) != 1:
        raise ValueError("лишние аргументы команды")
    if name == "help":
        return HELP
    if name == "list":
        return _listing(debugger)
    if name == "breakpoints":
        return ", ".join(f"{fn}:{i}" for fn, i in debugger.breakpoints) or "Точек нет"
    if name == "stack":
        return "Стек " + _values(machine.snapshot().stack)
    if name == "locals":
        return "Ячейки " + _values(machine.snapshot().locals)
    if name == "frames":
        return "\n".join(
            f"#{n} {frame.module}.{frame.function}[{frame.index}] "
            f"ячейки {_values(frame.locals)} стек {_values(frame.stack)}"
            for n, frame in enumerate(machine.frames())
        )
    if name == "step":
        debugger.step()
    elif name == "next":
        debugger.step_over()
    elif name == "finish":
        debugger.step_out()
    elif name == "continue":
        debugger.resume()
    elif name != "where":
        raise ValueError(f"неизвестная команда {name!r}, введите help")
    if name != "where" and debugger.at_breakpoint:
        return "Остановка — " + _where(machine)
    return _where(machine)


def session(machine: Machine, commands: TextIO, messages: TextIO) -> None:
    debugger = Debugger(machine)
    print("Отладчик — help для справки", file=messages)
    print(_where(machine), file=messages)
    while True:
        try:
            if commands.isatty():
                print("vm> ", end="", flush=True, file=messages)
            line = commands.readline()
        except (OSError, ValueError):
            raise VMError("Отладчик", "не удалось прочитать команду", machine.location()) from None
        if not line:
            return
        words = line.split()
        if not words:
            continue
        if words == ["quit"]:
            return
        try:
            print(_command(debugger, words), file=messages)
        except ValueError as exc:
            print(f"Отладчик — {exc}", file=messages)
