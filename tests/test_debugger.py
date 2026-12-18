import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vm.debug_console import session
from vm.debugger import Debugger
from vm.loader import load
from vm.machine import Machine
from vm.model import VMError
from .support import EXAMPLES, cli, example


class DebuggerTests(unittest.TestCase):
    def test_D01_before_print(self):
        output = io.StringIO()
        machine = Machine(load(EXAMPLES / "answer.json"), stdout=output)
        debugger = Debugger(machine)
        debugger.add_breakpoint("main", 0)
        debugger.add_breakpoint("main", 1)
        debugger.resume()
        self.assertEqual(machine.snapshot().index, 0)
        debugger.resume()
        self.assertEqual(machine.snapshot().index, 1)
        self.assertEqual(machine.snapshot().stack, (42,))
        self.assertEqual(output.getvalue(), "")
        debugger.step()
        self.assertEqual(output.getvalue(), "42\n")
        self.assertEqual(machine.snapshot().index, 2)
        debugger.resume()
        self.assertTrue(machine.halted)
        final = machine.snapshot()
        debugger.step()
        debugger.resume()
        self.assertEqual(machine.snapshot(), final)
        self.assertEqual(output.getvalue(), "42\n")

    def test_D02_loop(self):
        output = io.StringIO()
        machine = Machine(load(EXAMPLES / "sum.json"), stdin=io.StringIO("3"), stdout=output)
        debugger = Debugger(machine)
        debugger.add_breakpoint("main", 4)
        step = machine.step

        def bounded_step():
            self.assertLess(machine.step.call_count, 100)
            step()

        with patch.object(machine, "step", side_effect=bounded_step):
            debugger.resume()
            self.assertEqual(machine.snapshot().locals, (3, 0))
            debugger.resume()
            self.assertEqual(machine.snapshot().locals, (2, 3))
            self.assertEqual(machine.snapshot().index, 4)
            debugger.remove_breakpoint("main", 4)
            debugger.resume()
        self.assertTrue(machine.halted)
        self.assertEqual(output.getvalue(), "6\n")

    def test_D02_self_jump(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "loop.json"
            data = example("answer")
            data["functions"]["main"]["code"] = [[11, 0]]
            path.write_text(json.dumps(data), encoding="utf-8")
            result = cli("debug", path, data="break 0\ncontinue\ncontinue\nquit\n")
            self.assertEqual((result.returncode, result.stdout), (0, ""))
            self.assertEqual(result.stderr.count("Остановка —"), 2)

    def test_D03_recursive_frames_and_inspection(self):
        machine = Machine(load(EXAMPLES / "factorial.json"), stdin=io.StringIO("5"),
                          stdout=io.StringIO())
        debugger = Debugger(machine)
        debugger.add_breakpoint("fact", 0)
        debugger.resume()
        debugger.resume()
        before = machine.frames()
        self.assertEqual([(s.function, s.index, s.locals, s.stack) for s in before], [
            ("main", 2, (), ()), ("fact", 11, (5,), (5,)), ("fact", 0, (4,), ()),
        ])
        messages = io.StringIO()
        session(machine, io.StringIO("where\nlocals\nstack\nframes\nquit\n"), messages)
        self.assertEqual(machine.frames(), before)
        self.assertIn("factorial.fact[0] LOAD 0", messages.getvalue())
        self.assertIn("#1 factorial.fact[11] ячейки [5] стек [5]", messages.getvalue())
        self.assertIn("#2 factorial.fact[0] ячейки [4] стек []", messages.getvalue())
        debugger.step()
        self.assertEqual(machine.snapshot().stack, (4,))
        self.assertEqual(before[-1].stack, ())

    def test_D04_recover_from_bad_commands(self):
        commands = ("help\n\nwrong\nbreak\nbreak -1\nbreak absent:0\nbreak main:3\n"
                    "delete 0\nstep extra\nbreak 1\nbreak 1\nbreakpoints\ncontinue\n"
                    "delete 1\nbreakpoints\ncontinue\nstep\nquit\n")
        result = cli("debug", EXAMPLES / "answer.json", data=commands)
        self.assertEqual((result.returncode, result.stdout), (0, "42\n"))
        for part in ("неизвестная команда", "требует один адрес", "ожидается адрес",
                     "неизвестная функция", "вне диапазона", "нет точки останова",
                     "лишние аргументы", "\nmain:1\n", "Остановка —", "Точек нет"):
            self.assertIn(part, result.stderr)
        self.assertEqual(result.stderr.count("Программа завершена"), 2)
        self.assertNotIn("Traceback", result.stderr)

    def test_D04_debug_errors(self):
        broken = io.StringIO()
        broken.close()
        with self.assertRaisesRegex(VMError, "Отладчик.*не удалось прочитать команду"):
            session(Machine(load(EXAMPLES / "answer.json")), broken, io.StringIO())
        for args, data, message in [
            (("factorial.json", "--input", EXAMPLES / "missing.in"), "", "открыть ввод"),
            (("errors/branch.json",), "continue\n", "Верификация"),
            (("errors/division.json",), "continue\n0\n", "деление на ноль"),
            (("sum.json",), "step\n", "конец входного потока"),
        ]:
            with self.subTest(message=message):
                result = cli("debug", EXAMPLES / args[0], *args[1:], data=data)
                self.assertEqual((result.returncode, result.stdout), (1, ""))
                self.assertIn(message, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
        result = cli("debug", EXAMPLES / "sum.json", "--input")
        self.assertEqual(result.returncode, 2)
        self.assertIn("debug", result.stderr)

    def test_D05_equivalence(self):
        path = EXAMPLES / "factorial.json"
        script = (EXAMPLES / "factorial.dbg").read_text(encoding="utf-8")
        args = ("debug", path, "--input", EXAMPLES / "factorial.in")
        normal = cli("run", path, data="5\n")
        stepped = cli(*args, data="step\n" * 100)
        resumed = cli(*args, data=script)
        interactive = cli("debug", path, data="continue\n5\nquit\n")
        self.assertEqual(normal.stderr, "")
        for result in (normal, stepped, resumed, interactive):
            self.assertEqual((result.returncode, result.stdout), (0, "120\n"))
        self.assertEqual(resumed.stderr.count("Остановка —"), 2)
        self.assertIn("Стек [4]", resumed.stderr)
        self.assertIn("Программа завершена", stepped.stderr)
        self.assertIn("READ — введите", interactive.stderr)
