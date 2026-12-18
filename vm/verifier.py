"""Проверка высот стека и обязательной инициализации ячеек по графу управления."""

from collections import deque

from .isa import ISA, Flow, Op
from .model import Function, Program, VMError


def _verify_function(program: Program, function: Function) -> dict[int, int]:
    code = function.code
    heights = {0: 0}
    # Бит i равен 1, если ячейка i записана на всех известных путях.
    # При входе инициализированы только параметры текущего кадра.
    initialized = {0: (1 << function.params) - 1}
    pending = deque([0])
    queued = {0}
    failure = None
    expected = Op.HALT if function is program.main else Op.RET

    def error(index, reason):
        return VMError("Верификация", reason, program.location(function, index))

    while pending:
        index = pending.popleft()
        queued.remove(index)
        instruction = code[index]
        op, arg = instruction.op, instruction.operand
        spec = ISA[op]
        height = heights[index]

        # Другая ветвь может прийти сюда позднее с иной высотой.
        # В таком случае важнее показать конфликт в точке слияния.
        if spec.flow in (Flow.STOP, Flow.RETURN):
            if op is not expected:
                failure = failure or error(index, f"ожидается {expected.name} вместо {op.name}")
            elif height != spec.pops:
                reason = ("HALT требует пустого стека" if op is Op.HALT
                          else "RET требует ровно один результат")
                failure = failure or error(index, f"{reason}, получено {height}")
            continue

        pops = program.functions[arg].params if op is Op.CALL else spec.pops
        if height < pops:
            what = f"аргументов для {arg}" if op is Op.CALL else "значений на стеке"
            failure = failure or error(index, f"не хватает {what} (нужно {pops}, есть {height})")
            continue
        after = height - pops + spec.pushes
        written = initialized[index]
        if op is Op.STORE:
            written |= 1 << arg
        if spec.flow is Flow.JUMP:
            targets = (arg,)
        elif spec.flow is Flow.BRANCH:
            targets = (arg, index + 1)
        else:
            targets = (index + 1,)

        for target in targets:
            if target == len(code):
                failure = failure or error(index, f"выход за границы функции без {expected.name}")
                continue
            if target in heights and heights[target] != after:
                raise error(target, f"конфликт высот стека: {heights[target]} и {after} "
                                    f"(переход с адреса {index})")
            # Более длинная ветвь может отменить гарантию уже после обхода
            # короткой. В этом случае обновляем и все зависимые адреса.
            if target in initialized:
                common = initialized[target] & written
                if common == initialized[target]:
                    continue
            else:
                heights[target] = after
                common = written
            initialized[target] = common
            if target not in queued:
                pending.append(target)
                queued.add(target)

    if failure:
        raise failure
    for index, mask in initialized.items():
        instruction = code[index]
        if instruction.op is Op.LOAD and not (mask & (1 << instruction.operand)):
            raise error(index, f"возможен путь без записи в ячейку {instruction.operand}")
    return heights


def verify(program: Program) -> dict[str, dict[int, int]]:
    """Вернуть высоты перед достижимыми командами каждой функции или вызвать VMError."""
    return {name: _verify_function(program, fn) for name, fn in program.functions.items()}
