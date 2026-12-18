.module factorial
.func main 0 0
    READ
    CALL fact
    PRINT
    HALT
.end

# Для неотрицательного N вычисляем N! рекурсивно.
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
