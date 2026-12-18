"""Данные программы и место ошибки. Изменяемое состояние хранится в машине."""

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping, Optional, Union

from .isa import Op


@dataclass(frozen=True)
class SourcePosition:
    file: str
    line: int

    def __str__(self):
        return f"{self.file}:{self.line}"


@dataclass(frozen=True)
class Instruction:
    op: Op
    operand: Optional[Union[int, str]] = None
    source: Optional[SourcePosition] = field(default=None, compare=False)


@dataclass(frozen=True)
class Function:
    name: str
    local_count: int
    code: tuple[Instruction, ...]
    params: int = 0
    module: Optional[str] = None
    path: Optional[str] = None


@dataclass(frozen=True)
class Module:
    """Отдельный объектный файл до разрешения внешних ссылок."""
    name: str
    functions: Mapping[str, Function]
    imports: Mapping[str, int]
    exports: frozenset[str]
    path: Optional[str] = None

    def __post_init__(self):
        object.__setattr__(self, "functions", MappingProxyType(dict(self.functions)))
        object.__setattr__(self, "imports", MappingProxyType(dict(self.imports)))


def function_key(entry: str, module: str, name: str) -> str:
    """Сохранить короткие имена приложения для совместимости с этапом 4.1."""
    return name if module == entry else f"{module}.{name}"


@dataclass(frozen=True)
class Program:
    """Единая таблица функций. Операнд CALL уже является ключом таблицы."""
    module: str
    functions: Mapping[str, Function]
    path: Optional[str] = None

    def __post_init__(self):
        object.__setattr__(self, "functions", MappingProxyType(dict(self.functions)))

    @property
    def main(self) -> Function:
        return self.functions["main"]

    def location(self, function: Function, index: int) -> "Location":
        current = function.code[index] if 0 <= index < len(function.code) else None
        return Location(function.path if function.module else self.path,
                        function.module or self.module, function.name, index,
                        current.op if current else None, current.source if current else None)


@dataclass(frozen=True)
class Location:
    path: Optional[str] = None
    module: Optional[str] = None
    function: Optional[str] = None
    index: Optional[int] = None
    op: Optional[Op] = None
    source: Optional[SourcePosition] = None

    def __str__(self):
        address = self.module or ""
        if self.function:
            address += f".{self.function}"
        if self.index is not None:
            address += f"[{self.index}]"
        if self.op is not None:
            address += f" {self.op.name}"
        return " ".join(str(part) for part in (self.path, address, self.source) if part)


class VMError(Exception):
    def __init__(self, stage: str, reason: str, location: Location):
        self.stage = stage
        self.reason = reason
        self.location = location
        super().__init__(" — ".join(filter(None, (stage, str(location), reason))))
