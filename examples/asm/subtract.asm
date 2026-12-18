.module subtract
.func main 0 0
    PUSH 9
    PUSH 4
    CALL sub
    PRINT
    HALT
.end

.func sub 2 2
    LOAD 0
    LOAD 1
    SUB
    RET
.end
