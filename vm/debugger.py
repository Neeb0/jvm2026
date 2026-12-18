"""Управление шагами ВМ и точками останова перед инструкциями."""

from typing import Optional

from .machine import Machine


class Debugger:
    def __init__(self, machine: Machine):
        self.machine = machine
        self._breakpoints: set[tuple[str, int]] = set()
        self._stopped = False

    @property
    def breakpoints(self) -> tuple[tuple[str, int], ...]:
        return tuple(sorted(self._breakpoints))

    @property
    def at_breakpoint(self) -> bool:
        return self._stopped

    def _validate(self, function: str, index: int) -> None:
        target = self.machine.program.functions.get(function)
        if target is None:
            raise ValueError(f"неизвестная функция {function!r}")
        if type(index) is not int or not 0 <= index < len(target.code):
            raise ValueError(f"адрес {function}[{index}] вне диапазона 0–{len(target.code) - 1}")

    def add_breakpoint(self, function: str, index: int) -> None:
        self._validate(function, index)
        self._breakpoints.add((function, index))

    def remove_breakpoint(self, function: str, index: int) -> None:
        self._validate(function, index)
        if (function, index) not in self._breakpoints:
            raise ValueError(f"нет точки останова {function}[{index}]")
        self._breakpoints.remove((function, index))

    def _on_breakpoint(self) -> bool:
        if self.machine.halted or not self._breakpoints:
            return False
        return (self.machine.current_key, self.machine.location().index) in self._breakpoints

    def step(self) -> None:
        self.machine.step()
        self._stopped = self._on_breakpoint()

    def resume(self) -> None:
        """Пропустить только уже показанную остановку, включая случай JMP на себя."""
        if self._stopped:
            self.step()
        else:
            # Точка могла быть поставлена на текущей команде до первого шага.
            self._stopped = self._on_breakpoint()
        self._advance()

    def step_over(self) -> None:
        """Выполнить команду и дождаться возврата, если это CALL."""
        depth = self.machine.depth
        self.step()
        self._advance(depth)

    def step_out(self) -> None:
        """Вернуться из текущего кадра, а из main дойти до HALT."""
        depth = self.machine.depth
        self.step()
        self._advance(depth - 1)

    def _advance(self, target_depth: Optional[int] = None) -> None:
        while not self.machine.halted and not self._stopped:
            if target_depth is not None and self.machine.depth <= target_depth:
                return
            self.step()
