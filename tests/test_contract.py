import unittest

from vm.isa import ISA, RESERVED_V1, Op
from .support import CASES, EXAMPLES, ROOT, example


class ContractTests(unittest.TestCase):
    def test_C01_file(self):
        data = example("answer")
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["module"], "answer")
        self.assertEqual(data["functions"], {
            "main": {"locals": 0, "code": [[1, 42], [14], [15]]}
        })

    def test_C02_documented_isa(self):
        doc = (ROOT / "docs/format.md").read_text(encoding="utf-8")
        self.assertEqual(set(ISA) - RESERVED_V1.keys(), set(range(1, 16)))
        self.assertEqual(set(ISA), set(range(1, 18)))
        self.assertEqual(set(ISA), set(Op))
        self.assertEqual(RESERVED_V1, {16: "CALL", 17: "RET"})
        for op, spec in ISA.items():
            operand = spec.operand.value if spec.operand else "—"
            pops = "params" if spec.pops is None else spec.pops
            row = (f"| {op.value} | {op.name} | {operand} | "
                   f"{pops} → {spec.pushes} | {spec.flow.value} |")
            self.assertIn(row, doc)

    def test_C03_examples(self):
        for name, count in (("sum", 4), ("min", 3)):
            self.assertEqual(len(CASES[name]), count)
            self.assertEqual(example(name)["functions"]["main"]["locals"], 2)
            data = (EXAMPLES / f"{name}.in").read_text(encoding="utf-8")
            self.assertIn(data, [stdin for stdin, _ in CASES[name]])
        code = example("errors/jump")["functions"]["main"]["code"]
        self.assertEqual(code[1], [Op.JMP, len(code)])
