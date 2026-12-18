import io
import itertools
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vm.isa import ISA, RESERVED_V1, Op
from vm.loader import load
from vm.machine import Machine
from vm.model import VMError
from .support import CASES, EXAMPLES, cli, program


class CoreTests(unittest.TestCase):
    def assert_output(self, name, data, expected):
        result = cli("run", EXAMPLES / f"{name}.json", data=data)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, expected, ""))

    def test_B01_sum(self):
        for data, expected in CASES["sum"]:
            with self.subTest(data=data):
                self.assert_output("sum", data, expected)
        self.assert_output("sum", "-1\n", "0\n")

    def test_B02_minimum(self):
        for data, expected in CASES["min"]:
            with self.subTest(data=data):
                self.assert_output("min", data, expected)

    def test_B01_B02_reference_values(self):
        def check(loaded, inputs, expected):
            output = io.StringIO()
            stream = io.StringIO("\n".join(map(str, inputs)))
            machine = Machine(loaded, stdin=stream, stdout=output)
            for _ in range(5000):
                if machine.halted:
                    break
                machine.step()
            self.assertTrue(machine.halted, inputs)
            self.assertEqual(machine.snapshot().stack, ())
            self.assertEqual(output.getvalue(), f"{expected}\n", inputs)

        total = load(EXAMPLES / "sum.json")
        for n in range(201):
            check(total, [n], n * (n + 1) // 2)
        minimum = load(EXAMPLES / "min.json")
        for x, y in itertools.product(range(-10, 11), repeat=2):
            check(minimum, [x, y], min(x, y))

    def test_B03_branches(self):
        for value, index in [(0, 4), (1, 3), (-1, 3)]:
            machine = Machine(program([[1, 9], [1, value], [12, 4], [11, 0], [15]]))
            for _ in range(3):
                machine.step()
            self.assertEqual(machine.snapshot().index, index)
            self.assertEqual(machine.snapshot().stack, (9,))
            if index == 3:
                machine.step()
                self.assertEqual(machine.snapshot().index, 0)
                self.assertEqual(machine.snapshot().stack, (9,))

    def assert_error(self, path, data, *parts):
        result = cli("run", path, data=data)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)
        for part in (str(path), *parts):
            self.assertIn(part, result.stderr)
        return result.stderr

    def test_B04_input(self):
        self.assert_output("min", " -12 \n+03", "-12\n")
        for data in ("abc\n", "\n", "  ", "1.2", "1_0", "7 8", "+"):
            with self.subTest(data=data):
                self.assert_error(EXAMPLES / "sum.json", data,
                                  "Исполнение", "sum.main[0] READ", "целое число")
        self.assert_error(EXAMPLES / "min.json", "7\n", "minimum.main[2] READ", "конец")

    def test_B04_diagnostics(self):
        errors = EXAMPLES / "errors"
        message = self.assert_error(errors / "jump.json", "", "Загрузка",
                                    "bad_jump.main[1] JMP", "адрес перехода")
        self.assertNotIn("конец входного потока", message)
        self.assert_error(errors / "division.json", "0\n", "Исполнение",
                          "division.main[2] DIV", "деление на ноль")
        self.assert_error(errors / "uninitialized.json", "", "Верификация",
                          "uninitialized.main[0] LOAD", "ячейку 0")
        with self.assertRaisesRegex(VMError, r"Исполнение.*uninitialized.main\[0\] LOAD.*ячейку 0"):
            Machine(load(errors / "uninitialized.json")).step()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "файл с пробелами.json"
            self.assert_error(path, "", "Загрузка", "файл не найден")
            path.write_text("{", encoding="utf-8")
            self.assert_error(path, "", "Загрузка", "JSON", "строка 1")
            path.write_bytes((EXAMPLES / "answer.json").read_bytes())
            result = cli("run", path)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "42\n", ""))

    def test_B04_stream_errors(self):
        stream = io.StringIO()
        stream.close()
        with self.assertRaisesRegex(VMError, "READ.*прочитать"):
            Machine(program([[13]]), stdin=stream).step()
        with self.assertRaisesRegex(VMError, "PRINT.*вывести"):
            Machine(program([[1, 9], [14]]), stdout=stream).run()

    def test_B05_isolation(self):
        for name, data, expected in [("sum", "5\n", "15\n"), ("min", "8\n3\n", "3\n")]:
            loaded = load(EXAMPLES / f"{name}.json")
            out = io.StringIO()
            machine = Machine(loaded, stdin=io.StringIO(data), stdout=out)
            start = machine.snapshot()
            self.assertEqual((start.index, start.locals, start.stack), (0, (None, None), ()))
            for _ in range(100):
                if machine.halted:
                    break
                machine.step()
            self.assertTrue(machine.halted)
            self.assertEqual(out.getvalue(), expected)
            self.assert_output(name, data, out.getvalue())

            normal_out = io.StringIO()
            normal = Machine(loaded, stdin=io.StringIO(data), stdout=normal_out)
            self.assertEqual(normal.snapshot(), start)
            step = normal.step

            def bounded_step():
                self.assertLessEqual(normal.step.call_count, 100)
                step()

            with patch.object(normal, "step", side_effect=bounded_step):
                normal.run()
            self.assertEqual(normal.snapshot(), machine.snapshot())
            self.assertEqual(normal_out.getvalue(), out.getvalue())

    def test_B05_stack_effects(self):
        for op in ISA.keys() - RESERVED_V1.keys():
            spec = ISA[op]
            with self.subTest(op=op):
                prefix = [[1, 8], [3, 0]] if op is Op.LOAD else []
                prefix += [[1, 2]] * spec.pops
                row = [op, 0] if spec.operand else [op]
                machine = Machine(program(prefix + [row]), stdin=io.StringIO("7"),
                                  stdout=io.StringIO())
                for _ in prefix:
                    machine.step()
                before = machine.snapshot()
                machine.step()
                self.assertEqual(len(machine.snapshot().stack) - len(before.stack), spec.delta)
                if spec.pops:
                    with self.assertRaisesRegex(VMError, "не хватает"):
                        Machine(program([row])).step()

    def test_B06_console(self):
        self.assert_output("answer", "", "42\n")
        self.assert_output("expression", "", "16\n")
        self.assert_output("errors/division", "3\n", "14\n")
        for args in ([], ["run"], ["unknown", "a.json"]):
            result = cli(*args)
            self.assertEqual((result.returncode, result.stdout), (2, ""))
            self.assertIn("python3 -m vm run", result.stderr)
        help_result = cli("--help")
        self.assertEqual((help_result.returncode, help_result.stderr), (0, ""))
