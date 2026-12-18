import io
import unittest

from vm.debug_console import session
from vm.debugger import Debugger
from vm.loader import load
from vm.machine import Machine
from .support import EXAMPLES, cli


class NavigationTests(unittest.TestCase):
    def setUp(self):
        self.out = io.StringIO()
        self.machine = Machine(load(EXAMPLES / "factorial.json"),
                               stdin=io.StringIO("5"), stdout=self.out)
        self.debugger = Debugger(self.machine)

    def state(self):
        frame = self.machine.snapshot()
        return self.machine.depth, frame.function, frame.index, frame.stack

    def test_step_and_next_stop_once_before_print(self):
        for command in ("step", "next"):
            with self.subTest(command=command):
                result = cli("debug", EXAMPLES / "answer.json",
                             data=f"break 1\n{command}\nstack\ncontinue\nquit\n")
                self.assertEqual((result.returncode, result.stdout), (0, "42\n"))
                self.assertEqual(result.stderr.count("Остановка —"), 1)
                self.assertIn("answer.main[1] PRINT\nСтек [42]", result.stderr)
                self.assertIn("Программа завершена", result.stderr)

    def test_step_into_call_then_resume_at_next_invocation(self):
        self.debugger.add_breakpoint("fact", 0)
        self.debugger.step()  # READ
        self.debugger.step()  # CALL fact(5)
        self.assertTrue(self.debugger.at_breakpoint)
        self.assertEqual(self.state(), (2, "fact", 0, ()))
        self.debugger.resume()
        self.assertTrue(self.debugger.at_breakpoint)
        self.assertEqual(self.state(), (3, "fact", 0, ()))
        self.assertEqual(self.machine.snapshot().locals, (4,))

    def test_over_recursive_call_then_out(self):
        self.debugger.add_breakpoint("fact", 10)
        self.debugger.resume()
        self.assertEqual(self.state(), (2, "fact", 10, (5, 4)))
        self.debugger.remove_breakpoint("fact", 10)
        self.debugger.step_over()
        self.assertEqual(self.state(), (2, "fact", 11, (5, 24)))
        self.debugger.step_out()
        self.assertEqual(self.state(), (1, "main", 2, (120,)))
        self.assertEqual(self.out.getvalue(), "")
        self.debugger.step_out()
        self.assertTrue(self.machine.halted)
        self.debugger.step_over()
        self.debugger.step_out()
        self.assertEqual(self.out.getvalue(), "120\n")

    def test_breakpoints_interrupt_over_and_out(self):
        self.debugger.step_over()
        self.assertEqual(self.state(), (1, "main", 1, (5,)))
        self.debugger.add_breakpoint("fact", 0)
        self.debugger.step_over()
        self.assertTrue(self.debugger.at_breakpoint)
        self.assertEqual(self.state(), (2, "fact", 0, ()))
        self.debugger.step_out()
        self.assertEqual(self.state(), (3, "fact", 0, ()))
        self.assertTrue(self.debugger.at_breakpoint)
        self.debugger.remove_breakpoint("fact", 0)
        self.debugger.step_out()
        self.assertEqual(self.state(), (2, "fact", 11, (5, 24)))
        self.assertFalse(self.debugger.at_breakpoint)
        self.debugger.resume()
        self.assertEqual(self.out.getvalue(), "120\n")

    def test_return_breakpoint_and_resume(self):
        self.debugger.add_breakpoint("main", 2)
        self.debugger.step()
        self.debugger.step_over()
        self.assertTrue(self.debugger.at_breakpoint)
        self.assertEqual(self.out.getvalue(), "")
        self.debugger.resume()
        self.assertTrue(self.machine.halted)
        self.assertEqual(self.out.getvalue(), "120\n")

    def test_listing_at_boundaries_preserves_frames(self):
        for halted in (False, True):
            if halted:
                self.machine.run()
            before = self.machine.frames()
            messages = io.StringIO()
            session(self.machine, io.StringIO("list\nquit\n"), messages)
            self.assertEqual(before, self.machine.frames())
            text = messages.getvalue()
            self.assertIn("factorial.main\n", text)
            self.assertIn("CALL fact", text)
            self.assertRegex(text, r"> +3 +HALT" if halted else r"> +0 +READ")
            self.assertNotIn("MUL", text)

    def test_console_navigation(self):
        commands = (EXAMPLES / "navigation.dbg").read_text(encoding="utf-8")
        aliases = commands.replace("next", "step over").replace("finish", "step out")
        for data in (commands, aliases):
            result = cli("debug", EXAMPLES / "factorial.json", "--input",
                         EXAMPLES / "factorial.in", data=data)
            self.assertEqual((result.returncode, result.stdout), (0, "120\n"))
            self.assertRegex(result.stderr, r">\* +10 +CALL fact")
            self.assertIn("Стек [5, 24]", result.stderr)
            self.assertIn("Стек [120]", result.stderr)
            self.assertNotIn("неизвестная команда", result.stderr)
