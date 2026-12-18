"""Исполнение инструкций на собственном стеке кадров ВМ."""

import operator
import re
import sys
from dataclasses import dataclass, field
from typing import Optional, TextIO

from .isa import ISA, Flow, Op
from .model import Function, Location, Program, VMError, function_key


@dataclass
class _Frame:
    function: Function
    locals: list[Optional[int]] = field(init=False)
    stack: list[int] = field(default_factory=list)
    index: int = 0

    def __post_init__(self):
        self.locals = [None] * self.function.local_count


@dataclass(frozen=True)
class Snapshot:
    module: str
    function: str
    index: int
    locals: tuple[Optional[int], ...]
    stack: tuple[int, ...]
    halted: bool


_BINARY = {
    Op.ADD: operator.add,
    Op.SUB: operator.sub,
    Op.MUL: operator.mul,
    Op.DIV: operator.floordiv,
    Op.MOD: operator.mod,
    Op.EQ: operator.eq,
    Op.LT: operator.lt,
}


class Machine:
    def __init__(self, program: Program, *, stdin: Optional[TextIO] = None,
                 stdout: Optional[TextIO] = None, max_depth: int = 1024):
        if type(max_depth) is not int or max_depth < 1:
            raise ValueError("max_depth должно быть положительным целым числом")
        self._program = program
        self._frames = [_Frame(program.main)]
        self._max_depth = max_depth
        self._stdin = sys.stdin if stdin is None else stdin
        self._stdout = sys.stdout if stdout is None else stdout
        self._halted = False

    @property
    def halted(self) -> bool:
        return self._halted

    @property
    def program(self) -> Program:
        return self._program

    @property
    def depth(self) -> int:
        """Число кадров, включая main, без создания снимков."""
        return len(self._frames)

    @property
    def current_key(self) -> str:
        fn = self._frames[-1].function
        return function_key(self.program.module, fn.module or self.program.module, fn.name)

    def _snapshot(self, frame: _Frame) -> Snapshot:
        return Snapshot(frame.function.module or self.program.module, frame.function.name, frame.index,
                        tuple(frame.locals), tuple(frame.stack), self.halted)

    def snapshot(self) -> Snapshot:
        return self._snapshot(self._frames[-1])

    def frames(self) -> tuple[Snapshot, ...]:
        """Снимки от main до активного вызова включительно."""
        return tuple(self._snapshot(frame) for frame in self._frames)

    def location(self) -> Location:
        """Адрес активной команды без копирования стека и ячеек."""
        frame = self._frames[-1]
        return self.program.location(frame.function, frame.index)

    def _error(self, reason: str) -> VMError:
        return VMError("Исполнение", reason, self.location())

    def _read_integer(self) -> int:
        try:
            line = self._stdin.readline()
        except (OSError, ValueError):
            raise self._error("не удалось прочитать строку") from None
        if line == "":
            raise self._error("конец входного потока")
        text = line.strip()
        if not re.fullmatch(r"[+-]?[0-9]+", text):
            raise self._error("ожидается целое число в отдельной строке")
        try:
            return int(text)
        except ValueError:
            raise self._error("слишком длинное целое число") from None

    def _call(self, function: Function) -> None:
        stack = self._frames[-1].stack
        count = function.params
        if len(stack) < count:
            raise self._error(f"не хватает аргументов для {function.name} "
                              f"(нужно {count}, есть {len(stack)})")
        if len(self._frames) >= self._max_depth:
            raise self._error(f"превышен предел глубины вызовов ({self._max_depth})")
        callee = _Frame(function)
        if count:  # Срез [-0:] захватил бы весь стек.
            callee.locals[:count] = stack[-count:]
            del stack[-count:]
        self._frames.append(callee)

    def step(self) -> None:
        if self.halted:
            return
        frame = self._frames[-1]
        code = frame.function.code
        if not 0 <= frame.index < len(code):
            end = "HALT" if len(self._frames) == 1 else "RET"
            raise self._error(f"выход за границы функции без {end}")

        instruction = code[frame.index]
        op, arg = instruction.op, instruction.operand
        stack = frame.stack
        spec = ISA[op]
        if op is Op.RET:
            if len(self._frames) == 1:
                raise self._error("RET запрещён в main")
            if len(stack) != 1:
                raise self._error(f"RET требует ровно один результат, получено {len(stack)}")
            self._frames.pop()
            self._frames[-1].stack.append(stack[0])
            return

        required = spec.pops
        if required is not None and len(stack) < required:
            raise self._error(f"не хватает значений на стеке (нужно {required}, есть {len(stack)})")

        next_index = frame.index + 1
        if op is Op.CALL:
            self._call(self._program.functions[arg])
        elif op is Op.PUSH:
            stack.append(arg)
        elif op is Op.LOAD:
            value = frame.locals[arg]
            if value is None:
                raise self._error(f"в ячейку {arg} ещё не записано значение")
            stack.append(value)
        elif op is Op.STORE:
            frame.locals[arg] = stack.pop()
        elif op in _BINARY:
            # До успешного вычисления стек остаётся доступен для осмотра.
            left, right = stack[-2], stack[-1]
            if op in (Op.DIV, Op.MOD) and right == 0:
                raise self._error("деление на ноль")
            stack[-2:] = [int(_BINARY[op](left, right))]
        elif spec.flow is Flow.JUMP:
            next_index = arg
        elif spec.flow is Flow.BRANCH:
            if stack.pop() == 0:
                next_index = arg
        elif op is Op.READ:
            stack.append(self._read_integer())
        elif op is Op.PRINT:
            try:
                self._stdout.write(f"{stack[-1]}\n")
            except (OSError, ValueError):
                raise self._error("не удалось вывести число") from None
            stack.pop()
        elif spec.flow is Flow.STOP:
            if len(self._frames) != 1:
                raise self._error("HALT разрешён только в main")
            if stack:
                raise self._error("HALT требует пустого стека")
            self._halted = True
            return
        else:
            raise self._error("нет обработчика команды")
        frame.index = next_index

    def run(self) -> None:
        while not self.halted:
            self.step()
