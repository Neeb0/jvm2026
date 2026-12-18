import io
import unittest

from vm.loader import load
from vm.machine import Machine
from vm.model import VMError
from vm.verifier import verify
from .support import EXAMPLES, cli, function, module, program


class InitializationTests(unittest.TestCase):
    def test_partial_store_before_read(self):
        path = EXAMPLES / "errors/partial_store.json"
        out = io.StringIO()
        Machine(load(path), stdin=io.StringIO("1"), stdout=out).run()
        self.assertEqual(out.getvalue(), "42\n")
        for command in ("verify", "run", "debug"):
            with self.subTest(command=command):
                result = cli(command, path)
                self.assertEqual((result.returncode, result.stdout), (1, ""))
                self.assertRegex(result.stderr, r"Верификация.*partial_store.main\[4\] LOAD.*ячейку 0")
                self.assertNotIn("конец входного потока", result.stderr)

    def test_both_branches_write(self):
        for data, expected in [("0", "7\n"), ("1", "42\n")]:
            result = cli("run", EXAMPLES / "both_stores.json", data=data)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, expected, ""))

    def test_late_path_revisits_successors(self):
        # Короткая ветвь пишет 0. Длинная приходит к 10 позже, когда 11
        # уже проверен. Ячейка 1 записана на общем участке обоих путей.
        prefix = [[13], [12, 7], [11, 3], [11, 4], [11, 5], [11, 6], [11, 10],
                  [1, 5], [3, 0], [11, 10], [1, 9], [3, 1]]
        with self.assertRaisesRegex(VMError, r"main\[12\] LOAD.*ячейку 0"):
            verify(program(prefix + [[2, 0], [14], [15]]))
        verify(program(prefix + [[2, 1], [14], [15]]))

    def test_zero_iterations_and_back_edge(self):
        # Цикл может завершиться сразу, запись в теле недостаточна.
        body = [[13], [12, 5], [1, 7], [3, 0], [11, 0], [2, 0], [14], [15]]
        with self.assertRaisesRegex(VMError, r"main\[5\] LOAD.*ячейку 0"):
            verify(program(body))
        verify(program([[1, 0], [3, 0], [13], [12, 7], [1, 7], [3, 0],
                        [11, 2], [2, 0], [14], [15]]))
        verify(program([[1, 7], [3, 0], [13], [12, 0], [2, 0], [14], [15]]))

    def test_parameters_and_frame_isolation(self):
        main = function([[1, 4], [3, 0], [1, 7], [16, "f"], [14], [2, 0], [14], [15]], count=1)
        verify(module(main, f=function([[2, 0], [17]], params=1, count=2)))
        with self.assertRaisesRegex(VMError, r"f\[0\] LOAD.*ячейку 1"):
            verify(module(main, f=function([[2, 1], [17]], params=1, count=2)))
        callee = function([[1, 1], [3, 0], [2, 0], [17]], count=1)
        with self.assertRaisesRegex(VMError, r"main\[2\] LOAD.*ячейку 0"):
            verify(module(function([[16, "f"], [14], [2, 0], [14], [15]], count=1), f=callee))

    def test_unreachable_load_and_high_index(self):
        verify(program([[11, 2], [2, 0], [15]]))
        verify(program([[1, 9], [3, 65535], [2, 65535], [14], [15]], count=65536))
        with self.assertRaisesRegex(VMError, "ячейку 0"):
            verify(program([[1, 9], [3, 65535], [2, 0], [14], [15]], count=65536))
