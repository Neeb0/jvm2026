.module math
.export fact

# Оба пути ведут к RET, но при нуле на стеке нет результата.
.func fact 1 1
    LOAD 0
    JZ done
    PUSH 1
done:
    RET
.end
