"""필수 CLI 흐름과 파일 안전성을 검증한다."""

from __future__ import annotations

import csv
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from budget_app.model import Transaction
from budget_app.storage import Repository, newest_first


PROJECT = Path(__file__).resolve().parents[1]


class BudgetAppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.folder = Path(self.temporary.name)
        self.data = self.folder / "data"

    def run_cli(self, *args: str, stdin: str = "", data: Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "budget_app", "--data-dir", str(data or self.data), *args],
            input=stdin, text=True, capture_output=True, cwd=PROJECT, check=False,
        )

    def success(self, *args: str, stdin: str = "", data: Path | None = None) -> str:
        result = self.run_cli(*args, stdin=stdin, data=data)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def failure(self, *args: str, stdin: str = "", data: Path | None = None) -> str:
        result = self.run_cli(*args, stdin=stdin, data=data)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("[오류]", result.stderr)
        self.assertIn("[힌트]", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stderr

    def test_workflow_and_persistence(self) -> None:
        self.assertIn("데이터 없음", self.success("category", "list"))
        self.assertEqual({path.name for path in self.data.iterdir()}, {
            "transactions.jsonl", "categories.jsonl", "budgets.jsonl",
        })
        self.success("category", "add", "--name", "food")
        self.success("category", "add", "--name", "salary")
        self.success("category", "add", "--name", "unused")
        first = self.success("add", stdin="2024-01-20\nexpense\nfood\n20000\n저녁\nmeal,home\n").split("id=")[1].strip()
        second = self.success("add", stdin="2024-01-05\nincome\nsalary\n100000\n월급\npay\n").split("id=")[1].strip()
        third = self.success("add", stdin="2024-01-15\nexpense\nfood\n15000\n점심\nmeal\n").split("id=")[1].strip()
        listing = self.success("list", "--limit", "2").splitlines()
        self.assertEqual([line.split(" | ")[1] for line in listing], ["2024-01-20", "2024-01-15"])
        self.assertIn(third, listing[1])
        self.assertEqual(len(self.success("search", "--from", "2024-01-10", "--to", "2024-01-20", "--category", "food", "--type", "expense", "--q", "점", "--tag", "meal").splitlines()), 1)
        self.success("budget", "set", "--month", "2024-01", "--amount", "30000")
        summary = self.success("summary", "--month", "2024-01", "--top", "2")
        for expected in ("총 수입: 100000원", "총 지출: 35000원", "잔액: 65000원", "사용률 116.7%", "예산 초과", "food 35000원"):
            self.assertIn(expected, summary)
        self.assertIn("사용률 116.7%", self.success("summary", "--month", "2024-01"))
        self.assertIn("food", self.success("category", "list"))
        self.failure("category", "remove", "--name", "food")
        self.success("category", "remove", "--name", "unused")
        self.success("update", "--id", third, "--amount", "10000", "--memo", "간식", "--tags", "snack")
        self.assertIn("간식", self.success("search", "--tag", "snack"))
        self.success("delete", "--id", first)
        self.assertNotIn(first, self.success("list"))
        self.assertIn(second, self.success("list"))
        saved = (self.data / "transactions.jsonl").read_bytes()
        self.failure("delete", "--id", first)
        self.failure("update", "--id", "missing", "--amount", "1")
        self.assertEqual((self.data / "transactions.jsonl").read_bytes(), saved)
        self.assertIn("데이터 없음", self.success("summary", "--month", "2025-01"))

    def test_csv_roundtrip_and_bad_row_rollback(self) -> None:
        self.success("category", "add", "--name", "food")
        self.success("add", stdin="2024-02-01\nexpense\nfood\n123\n한글 메모\na,b\n")
        output = self.folder / "out.csv"
        self.assertIn("1 records", self.success("export", "--out", str(output), "--month", "2024-02"))
        with output.open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(list(rows[0]), ["date", "type", "category", "amount", "memo", "tags"])
        self.assertEqual(rows[0]["tags"], "a,b")
        self.assertEqual(rows[0]["memo"], "한글 메모")
        other = self.folder / "other"
        self.success("category", "add", "--name", "food", data=other)
        self.assertIn("imported=1", self.success("import", "--from", str(output), data=other))
        self.assertIn("한글 메모", self.success("list", data=other))
        self.assertEqual(len(list(Repository(other).iter_transactions())), 1)
        bad = self.folder / "bad.csv"
        bad.write_text("date,type,category,amount,memo,tags\n2024-02-02,expense,food,3,ok,x\n2024-02-03,expense,food,-1,bad,x\n", encoding="utf-8")
        before = (other / "transactions.jsonl").read_bytes()
        self.assertIn("3행", self.failure("import", "--from", str(bad), data=other))
        self.assertEqual((other / "transactions.jsonl").read_bytes(), before)
        self.failure("export", "--out", str(self.folder / "no.csv"))
        self.assertIn("1 records", self.success("export", "--out", str(self.folder / "range.csv"), "--from", "2024-02-01", "--to", "2024-02-28"))

    def test_errors_help_and_unchanged_file(self) -> None:
        self.success("category", "add", "--name", "food")
        for stdin in (
            "2024-13-01\nexpense\nfood\n1\n\n\n",
            "2024-01-01\nunknown\nfood\n1\n\n\n",
            "2024-01-01\nexpense\nmissing\n1\n\n\n",
            "2024-01-01\nexpense\nfood\n0\n\n\n",
        ):
            self.failure("add", stdin=stdin)
        self.failure("list", "--limit", "0")
        self.failure("summary", "--month", "2024-99")
        self.failure("search", "--from", "2024-02-01", "--to", "2024-01-01")
        self.failure("import", "--from", str(self.folder / "missing.csv"))
        self.failure("not-a-command")
        before = (self.data / "transactions.jsonl").read_bytes()
        self.failure("delete", "--id", "missing")
        self.assertEqual((self.data / "transactions.jsonl").read_bytes(), before)
        self.failure("update", "--id", "missing", "--amount", "1")
        self.assertEqual((self.data / "transactions.jsonl").read_bytes(), before)
        self.failure("budget", "set", "--month", "2024-01", "--amount", "9" * 5000)
        for args in (("--help",), ("add", "--help"), ("category", "add", "--help"), ("budget", "set", "--help")):
            self.assertIn("usage:", self.success(*args))

    def test_large_sort_uses_generator_and_keeps_order(self) -> None:
        items = (
            Transaction(str(number), f"2024-01-{number % 28 + 1:02d}", "expense", "food", 1)
            for number in range(2205)
        )
        result = list(newest_first(items, chunk_size=100))
        self.assertEqual(len(result), 2205)
        self.assertEqual([item.date for item in result], sorted((item.date for item in result), reverse=True))

    def test_corrupt_jsonl_reports_error(self) -> None:
        self.success("category", "list")
        (self.data / "transactions.jsonl").write_text("not-json\n", encoding="utf-8")
        self.failure("list")


if __name__ == "__main__":
    unittest.main()
