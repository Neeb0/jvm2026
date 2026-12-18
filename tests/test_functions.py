import io
import json
import unittest

from vm.loader import load, parse
from vm.machine import Machine
from vm.model import VMError
from .support import EXAMPLES, cli, example, function, module


class FunctionTests(unittest.TestCase):
    def test_F01_arguments_and_resume(self):
        program = load(EXAMPLES / "subtract.json")
        out = io.StringIO()
        machine = Machine(program, stdout=out)
        for _ in range(3):
            machine.step()
        caller, callee = machine.frames()
        self.assertEqual((caller.index, caller.stack), (3, ()))
        self.assertEqual((callee.function, callee.index, callee.locals, callee.stack),
                         ("sub", 0, (9, 4), ()))
        for _ in range(4):
            machine.step()
        self.assertEqual((machine.snapshot().index, machine.snapshot().stack), (3, (5,)))
        machine.step()
        machine.step()
        self.assertTrue(machine.halted)
        self.assertEqual(out.getvalue(), "5\n")

    def test_F02_no_arguments_and_private_locals(self):
        main = function([[1, 42], [3, 0], [1, 99], [16, "seven"], [4], [14], [15]], count=1)
        seven = function([[1, 7], [3, 0], [2, 0], [17]], count=1)
        machine = Machine(module(main, seven=seven))
        for _ in range(4):
            machine.step()
        caller, callee = machine.frames()
        self.assertEqual((caller.stack, caller.locals, callee.locals), ((99,), (42,), (None,)))
        for _ in range(4):
            machine.step()
        state, = machine.frames()
        self.assertEqual((state.stack, state.locals, state.index), ((99, 7), (42,), 4))
        self.assertEqual((caller.stack, callee.locals), ((99,), (None,)))

    def test_F03_factorial(self):
        for n, expected in [(0, 1), (1, 1), (5, 120)]:
            with self.subTest(n=n):
                result = cli("run", EXAMPLES / "factorial.json", data=f"{n}\n")
                self.assertEqual((result.returncode, result.stdout, result.stderr),
                                 (0, f"{expected}\n", ""))
        out = io.StringIO()
        machine = Machine(load(EXAMPLES / "factorial.json"), stdin=io.StringIO("5"),
                          stdout=out, max_depth=6)
        for _ in range(100):
            if len(machine.frames()) == 3:
                break
            machine.step()
        _, outer, inner = machine.frames()
        self.assertEqual((outer.locals, outer.stack, inner.locals), ((5,), (5,), (4,)))
        for _ in range(100):
            if machine.halted:
                break
            machine.step()
        self.assertTrue(machine.halted)
        self.assertEqual(machine.frames(), (machine.snapshot(),))
        self.assertEqual((machine.snapshot().function, out.getvalue()), ("main", "120\n"))

    def test_F03_depth_limit(self):
        program = load(EXAMPLES / "factorial.json")
        for invalid in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                Machine(program, max_depth=invalid)
        machine = Machine(program, stdin=io.StringIO("5"), max_depth=2)
        for _ in range(30):
            if machine.snapshot().function == "fact" and machine.snapshot().index == 10:
                break
            machine.step()
        before = machine.frames()
        with self.assertRaisesRegex(VMError, r"fact\[10\] CALL.*глубины"):
            machine.step()
        self.assertEqual(machine.frames(), before)
        self.assertEqual(before[-1].stack, (5, 4))

    def test_F03_deep_calls_without_python_recursion(self):
        main = function([[1, 1500], [16, "down"], [14], [15]])
        down = function([[2, 0], [12, 7], [2, 0], [1, 1], [5], [16, "down"], [17],
                         [1, 42], [17]], params=1, count=1)
        out = io.StringIO()
        machine = Machine(module(main, down=down), stdout=out, max_depth=1502)
        for _ in range(12000):
            if machine.halted:
                break
            machine.step()
        self.assertTrue(machine.halted)
        self.assertEqual(out.getvalue(), "42\n")
        self.assertEqual(len(machine.frames()), 1)

    def test_F04_execution_errors(self):
        call = function([[16, "f"], [14], [15]])
        for main, f, steps, message in [
            (function([[1, 9], [16, "f"]]), function([[17]], 2, 2), 1, "CALL.*не хватает"),
            (function([[17]]), function([[17]]), 0, "RET.*main"),
            (call, function([[15]]), 1, "HALT.*main"),
            (call, function([[17]]), 1, "RET.*ровно один"),
            (call, function([[1, 1], [1, 2], [17]]), 3, "RET.*ровно один"),
            (call, function([[1, 1]]), 2, r"f\[1\].*без RET"),
        ]:
            with self.subTest(message=message, steps=steps):
                machine = Machine(module(main, f=f))
                for _ in range(steps):
                    machine.step()
                before = machine.frames()
                with self.assertRaisesRegex(VMError, message):
                    machine.step()
                self.assertEqual(machine.frames(), before)
        result = cli("run", EXAMPLES / "errors/return.json")
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("bad_return.pair[2] RET", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_F04_signature_and_target_validation(self):
        main = function([[15]])
        for params in (-1, 2, True, 1.0, "1"):
            with self.subTest(params=params), self.assertRaisesRegex(VMError, "params"):
                module(main, f=function([[17]], params, 1))
        with self.assertRaisesRegex(VMError, "main не принимает"):
            module(function([[15]], 1, 1))
        with self.assertRaisesRegex(VMError, "имя функции"):
            module(main, **{"bad.name": function([[17]])})
        for row, reason in [
            ([16], "операндов"), ([16, "f", 0], "операндов"), ([17, 1], "операндов"),
            ([16, 1], "имя функции"), ([16, []], "имя функции"), ([16, "main"], "main"),
            ([16, "missing"], "неизвестная функция"), ([11, 1], "адрес перехода"),
        ]:
            with self.subTest(row=row), self.assertRaisesRegex(VMError, reason) as caught:
                module(function([[13], [14], [15]]), f=function([row]))
            self.assertEqual(caught.exception.stage, "Загрузка")
            self.assertIn("test.f[0]", str(caught.exception))
        data = example("subtract")
        data["version"] = 1
        with self.assertRaisesRegex(VMError, "неизвестное поле"):
            parse(json.dumps(data))

    def test_F05_loop(self):
        main = function([
            [1, 3], [3, 0], [1, 0],
            [2, 0], [12, 13],
            [2, 0], [16, "square"], [4],
            [2, 0], [1, 1], [5], [3, 0], [11, 3],
            [14], [15],
        ], count=1)
        square = function([[2, 0], [2, 0], [6], [17]], params=1, count=1)
        out = io.StringIO()
        machine = Machine(module(main, square=square), stdout=out, max_depth=2)
        returns = []
        for _ in range(100):
            if machine.halted:
                break
            machine.step()
            state = machine.snapshot()
            if state.function == "main" and state.index == 7:
                self.assertEqual(len(machine.frames()), 1)
                returns.append(state.stack)
        self.assertTrue(machine.halted)
        self.assertEqual(returns, [(0, 9), (9, 4), (13, 1)])
        self.assertEqual((machine.snapshot().stack, out.getvalue()), ((), "14\n"))
