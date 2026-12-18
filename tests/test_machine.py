import io
import unittest
from dataclasses import FrozenInstanceError

from vm.isa import Op
from vm.loader import load
from vm.machine import Machine
from vm.model import VMError
from .support import EXAMPLES, program


class StepTests(unittest.TestCase):
    def test_S01_steps_and_restart(self):
        expression = load(EXAMPLES / "expression.json")
        for _ in range(2):
            out = io.StringIO()
            machine = Machine(expression, stdout=out)
            for i, stack in enumerate([(), (5,), (5, 3), (8,), (8, 2), (16,), ()]):
                state = machine.snapshot()
                self.assertEqual((state.index, state.stack, state.halted), (i, stack, False))
                self.assertEqual(out.getvalue(), "16\n" if i == 6 else "")
                machine.step()
            self.assertTrue(machine.halted)
            end = machine.snapshot()
            self.assertEqual(end.index, 6)
            machine.step()
            machine.run()
            self.assertEqual(end, machine.snapshot())
            self.assertEqual(out.getvalue(), "16\n")

    def check_binary(self, op, left, right, expected):
        machine = Machine(program([[1, 99], [1, left], [1, right], [op]]))
        for _ in range(4):
            machine.step()
        stack = machine.snapshot().stack
        self.assertEqual(stack, (99, expected))
        self.assertIs(type(stack[-1]), int)

    def test_S02_arithmetic(self):
        for op, left, right, expected in [
            (Op.SUB, 9, 4, 5), (Op.SUB, 4, 9, -5),
            (Op.DIV, -7, 3, -3), (Op.MOD, -7, 3, 2),
            (Op.DIV, 7, -3, -3), (Op.MOD, 7, -3, -2),
            (Op.MUL, 2**70, 2**70, 2**140)
        ]:
            with self.subTest(op=op, left=left):
                self.check_binary(op, left, right, expected)

    def test_S03_locals_and_snapshot(self):
        machine = Machine(program([[1, 7], [3, 0], [1, 11], [3, 0], [2, 0], [2, 0], [2, 1]]))
        initial = machine.snapshot()
        with self.assertRaises(FrozenInstanceError):
            initial.index = -1
        for i, (value, stack) in enumerate([
            (None, (7,)), (7, ()), (7, (11,)), (11, ()), (11, (11,)), (11, (11, 11))
        ], start=1):
            machine.step()
            state = machine.snapshot()
            self.assertEqual((state.index, state.stack, state.locals), (i, stack, (value, None)))
        self.assertEqual(initial.locals, (None, None))
        with self.assertRaisesRegex(VMError, r"main\[6\] LOAD.*ячейку 1"):
            machine.step()
        self.assertEqual(machine.snapshot(), state)

    def test_S04_comparisons(self):
        for left, right, equal, less in [(2, 2, 1, 0), (2, 3, 0, 1), (3, 2, 0, 0)]:
            self.check_binary(Op.EQ, left, right, equal)
            self.check_binary(Op.LT, left, right, less)

    def test_S05_failures_preserve_operands(self):
        for op, values, reason in [
            (Op.ADD, [1], "не хватает"), (Op.PRINT, [], "не хватает"),
            (Op.DIV, [7, 0], "деление на ноль"), (Op.MOD, [7, 0], "деление на ноль")
        ]:
            with self.subTest(op=op):
                machine = Machine(program([[1, n] for n in values] + [[op]]))
                for _ in values:
                    machine.step()
                before = machine.snapshot()
                with self.assertRaisesRegex(VMError, reason) as caught:
                    machine.step()
                self.assertEqual(caught.exception.location.index, len(values))
                self.assertEqual(caught.exception.location.op, op)
                self.assertEqual(machine.snapshot(), before)

    def test_S06_halt(self):
        for code, reason in [
            ([[1, 4], [15]], r"main\[1\] HALT.*пустого стека"),
            ([[1, 4]], r"main\[1\].*без HALT"),
        ]:
            with self.assertRaisesRegex(VMError, reason):
                Machine(program(code)).run()
