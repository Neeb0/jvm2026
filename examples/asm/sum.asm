.module sum
# Ячейка 0 хранит счётчик, ячейка 1 — накопленную сумму.
.func main 0 2
    READ
    STORE 0
    PUSH 0
    STORE 1

loop:
    PUSH 0
    LOAD 0
    LT
    JZ done     ; выйти, если счётчик не положителен
    LOAD 1
    LOAD 0
    ADD
    STORE 1
    LOAD 0
    PUSH 1
    SUB
    STORE 0
    JMP loop

done: LOAD 1
    PRINT
    HALT
.end
