.module minimum
.func main 0 2
    READ
    STORE 0
    READ
    STORE 1

    LOAD 0
    LOAD 1
    LT
    JZ second
    LOAD 0
    JMP output
second:
    LOAD 1
output:
    PRINT
    HALT
.end
