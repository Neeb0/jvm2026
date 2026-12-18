import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from vm.isa import MAX_LOCALS, Op
from vm.loader import load, parse
from vm.model import Instruction, VMError
from .support import EXAMPLES, example, program


class LoaderTests(unittest.TestCase):
    def test_L01_load_only(self):
        output = io.StringIO()
        with patch("sys.stdin", io.StringIO("7\n")) as stream, redirect_stdout(output):
            result = load(EXAMPLES / "answer.json")
            load(EXAMPLES / "sum.json")
        self.assertEqual(stream.tell(), 0)
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(result.main.code, (
            Instruction(Op.PUSH, 42), Instruction(Op.PRINT), Instruction(Op.HALT)
        ))

    def test_L02_files(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "missing.json"
            with self.assertRaisesRegex(VMError, "файл не найден"):
                load(path)
            path.write_bytes(b"\xff")
            with self.assertRaisesRegex(VMError, "UTF-8"):
                load(path)
            with self.assertRaisesRegex(VMError, "прочитать файл"):
                load(folder)
        for text, reason in [
            ("{\n", "JSON, строка 2"), ("[]", "объект"), ("{}", "поле"),
            ('{"x":0,"x":1}', "повтор"), ("[" * 5000, "вложенность JSON|ошибка JSON, строка 1, столбец 5001")
        ]:
            with self.subTest(text=text[:20]), self.assertRaisesRegex(VMError, reason):
                parse(text)

    def test_L02_depth_error(self):
        with patch("vm.loader.json.loads", side_effect=RecursionError):
            with self.assertRaisesRegex(VMError, "слишком глубокая вложенность JSON"):
                parse("[]")

    def test_L02_schema(self):
        for field, value, reason in [
            ("version", 2, "params"), ("version", 3, "версия"), ("version", True, "версия"),
            ("version", 1.0, "версия"), ("module", "bad.name", "имя"),
            ("module", None, "имя"), ("functions", {}, "main"),
            ("functions", [], "объект"), ("functions", {"main": {}}, "поле"),
            ("extra", 0, "неизвестное поле"),
        ]:
            data = example("answer")
            data[field] = value
            with self.subTest(field=field, value=value), self.assertRaisesRegex(VMError, reason):
                parse(json.dumps(data))
        for count in (True, 1.0, -1, MAX_LOCALS + 1):
            with self.assertRaisesRegex(VMError, "locals"):
                program([[15]], count)
        for rows in (None, {}, [], [[]], [1]):
            with self.assertRaisesRegex(VMError, "массив"):
                program(rows)

    def test_L03_instructions(self):
        for row, reason in [
            ([0], "неизвестный код"), ([16], "CALL"), ([17], "RET"),
            ([1], "операндов"), ([14, 1], "операндов"), ([1, 0, 0], "операндов"),
            ([True, 1], "код операции"), ([1.0, 1], "код операции"),
            (["1", 1], "код операции"), ([1, "7"], "целым"),
            ([1, False], "целым"), ([1, 1.0], "целым"), ([11, None], "целым")
        ]:
            with self.subTest(row=row), self.assertRaisesRegex(VMError, reason) as caught:
                program([[15], row])
            self.assertEqual(caught.exception.stage, "Загрузка")
            self.assertIn("answer.main[1]", str(caught.exception))

    def test_L04_ranges(self):
        for op in (Op.LOAD, Op.STORE, Op.JMP, Op.JZ):
            for index in (0, 1):
                program([[op, index], [15]])
            for index in (-1, 2):
                with self.subTest(op=op, index=index), self.assertRaisesRegex(VMError, "вне"):
                    program([[op, index], [15]])
        with self.assertRaisesRegex(VMError, r"bad_jump.main\[1\] JMP.*адрес перехода"):
            load(EXAMPLES / "errors/jump.json")
