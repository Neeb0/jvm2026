"""Справочник инструкций и ограничений форматов 1 и 2."""

import re
from dataclasses import dataclass
from enum import Enum, IntEnum
from typing import Optional


VERSION = 2
MAX_LOCALS = 65536
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
EXTERNAL_NAME = re.compile(rf"{NAME.pattern}\.{NAME.pattern}")


def import_error(module: str, symbol: str, params: int) -> Optional[str]:
    if not EXTERNAL_NAME.fullmatch(symbol):
        return f"ожидается полное имя импорта модуль.функция, получено {symbol!r}"
    owner, name = symbol.split(".")
    if owner == module:
        return f"нельзя импортировать {symbol} из собственного модуля"
    if name == "main":
        return f"нельзя импортировать точку входа {symbol}"
    if type(params) is not int or not 0 <= params <= MAX_LOCALS:
        return f"число параметров импорта {symbol} должно быть целым от 0 до {MAX_LOCALS}"
    return None


def signature_error(name: str, params: int, count: int) -> Optional[str]:
    if type(count) is not int or not 0 <= count <= MAX_LOCALS:
        return f"locals должно быть целым от 0 до {MAX_LOCALS}"
    if type(params) is not int or not 0 <= params <= count:
        return "params должно быть целым от 0 до locals"
    if name == "main" and params:
        return "main не принимает аргументов"
    return None


class Op(IntEnum):
    PUSH = 1
    LOAD = 2
    STORE = 3
    ADD = 4
    SUB = 5
    MUL = 6
    DIV = 7
    MOD = 8
    EQ = 9
    LT = 10
    JMP = 11
    JZ = 12
    READ = 13
    PRINT = 14
    HALT = 15
    CALL = 16
    RET = 17


RESERVED_V1 = {op.value: op.name for op in (Op.CALL, Op.RET)}


class Operand(Enum):
    INTEGER = "число"
    LOCAL = "ячейка"
    TARGET = "адрес"
    FUNCTION = "функция"


class Flow(Enum):
    NEXT = "i+1"
    JUMP = "адрес"
    BRANCH = "0 → адрес, иначе i+1"
    STOP = "стоп"
    RETURN = "возврат"


@dataclass(frozen=True)
class Spec:
    pops: Optional[int]  # Для CALL число аргументов даёт сигнатура.
    pushes: int
    operand: Optional[Operand] = None
    flow: Flow = Flow.NEXT

    @property
    def operand_count(self) -> int:
        return int(self.operand is not None)

    @property
    def delta(self) -> Optional[int]:
        return None if self.pops is None else self.pushes - self.pops


ISA = {
    Op.PUSH: Spec(0, 1, Operand.INTEGER),
    Op.LOAD: Spec(0, 1, Operand.LOCAL),
    Op.STORE: Spec(1, 0, Operand.LOCAL),
    Op.ADD: Spec(2, 1),
    Op.SUB: Spec(2, 1),
    Op.MUL: Spec(2, 1),
    Op.DIV: Spec(2, 1),
    Op.MOD: Spec(2, 1),
    Op.EQ: Spec(2, 1),
    Op.LT: Spec(2, 1),
    Op.JMP: Spec(0, 0, Operand.TARGET, Flow.JUMP),
    Op.JZ: Spec(1, 0, Operand.TARGET, Flow.BRANCH),
    Op.READ: Spec(0, 1),
    Op.PRINT: Spec(1, 0),
    Op.HALT: Spec(0, 0, flow=Flow.STOP),
    Op.CALL: Spec(None, 1, Operand.FUNCTION),
    Op.RET: Spec(1, 0, flow=Flow.RETURN),
}
