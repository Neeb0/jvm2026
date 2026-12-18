.module math
.export fact

# Факториал для N >= 0. Внутреннему вызову не нужен импорт.
.func fact 1 1
    LOAD 0
    PUSH 2
    LT
    JZ recurse
    PUSH 1
    RET
recurse:
    LOAD 0
    LOAD 0
    PUSH 1
    SUB
    CALL fact
    MUL
    RET
.end
