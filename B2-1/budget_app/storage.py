"""JSONL 파일 저장과 제한된 메모리의 거래 정렬."""

from __future__ import annotations

from contextlib import ExitStack
import heapq
import json
import os
from pathlib import Path
import tempfile
from typing import Callable, Iterable, Iterator, TextIO

from .model import AppError, Transaction


def read_rows(path: Path) -> Iterator[dict[str, object]]:
    # 한 줄씩 읽어 거래 파일 전체를 메모리에 적재하지 않는다.
    with path.open("r", encoding="utf-8") as source:
        for number, line in enumerate(source, 1):
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("JSON 객체가 아님")
            except (json.JSONDecodeError, ValueError) as exc:
                raise AppError(f"{path.name} {number}행을 읽을 수 없습니다.", "JSONL 파일을 확인하세요.") from exc
            yield row


def write_row(target: TextIO, row: dict[str, object]) -> None:
    target.write(json.dumps(row, ensure_ascii=False) + "\n")


def replace_rows(path: Path, rows: Iterable[dict[str, object]]) -> None:
    # 모든 행 작성이 끝난 뒤에만 기존 파일을 교체한다.
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            for row in rows:
                write_row(output, row)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class Repository:
    """거래, 카테고리, 예산의 파일 입출력만 담당한다."""

    def __init__(self, data_dir: Path) -> None:
        data_dir.mkdir(parents=True, exist_ok=True)
        self.transactions = data_dir / "transactions.jsonl"
        self.categories = data_dir / "categories.jsonl"
        self.budgets = data_dir / "budgets.jsonl"
        for path in (self.transactions, self.categories, self.budgets):
            path.touch(exist_ok=True)

    def iter_transactions(self) -> Iterator[Transaction]:
        for row in read_rows(self.transactions):
            yield Transaction.from_record(row)

    def append(self, item: Transaction) -> None:
        with self.transactions.open("a", encoding="utf-8") as output:
            write_row(output, transaction_row(item))
            output.flush()
            os.fsync(output.fileno())

    def append_many(self, items: Iterable[Transaction]) -> None:
        def rows() -> Iterator[dict[str, object]]:
            for item in self.iter_transactions():
                yield transaction_row(item)
            for item in items:
                yield transaction_row(item)
        replace_rows(self.transactions, rows())

    def find(self, transaction_id: str) -> Transaction | None:
        return next((item for item in self.iter_transactions() if item.id == transaction_id), None)

    def change(self, transaction_id: str, replacement: Transaction | None) -> None:
        found = False

        def rows() -> Iterator[dict[str, object]]:
            nonlocal found
            for item in self.iter_transactions():
                if item.id == transaction_id:
                    found = True
                    if replacement is not None:
                        yield transaction_row(replacement)
                else:
                    yield transaction_row(item)
            if not found:
                raise AppError("해당 id의 거래가 없습니다.", "list 또는 search에서 id를 확인하세요.")

        replace_rows(self.transactions, rows())

    def list_categories(self) -> list[str]:
        try:
            return [str(row["name"]) for row in read_rows(self.categories)]
        except KeyError as exc:
            raise AppError("카테고리 파일이 손상되었습니다.", "categories.jsonl을 확인하세요.") from exc

    def save_categories(self, names: Iterable[str]) -> None:
        replace_rows(self.categories, ({"name": name} for name in names))

    def get_budget(self, month: str) -> int | None:
        for row in read_rows(self.budgets):
            try:
                if row["month"] == month:
                    return int(row["amount"])
            except (KeyError, TypeError, ValueError) as exc:
                raise AppError("예산 파일이 손상되었습니다.", "budgets.jsonl을 확인하세요.") from exc
        return None

    def set_budget(self, month: str, amount: int) -> None:
        def rows() -> Iterator[dict[str, object]]:
            found = False
            for row in read_rows(self.budgets):
                if row.get("month") == month:
                    found = True
                    yield {"month": month, "amount": amount}
                else:
                    yield row
            if not found:
                yield {"month": month, "amount": amount}
        replace_rows(self.budgets, rows())


def transaction_row(item: Transaction) -> dict[str, object]:
    return {
        "id": item.id, "date": item.date, "type": item.type,
        "category": item.category, "amount": item.amount,
        "memo": item.memo, "tags": list(item.tags),
    }


def newest_first(items: Iterable[Transaction], chunk_size: int = 1000) -> Iterator[Transaction]:
    """날짜순으로 정렬하되 작은 묶음을 임시 파일에 기록해 메모리 사용량을 제한한다."""
    key: Callable[[Transaction], tuple[str, str]] = lambda item: (item.date, item.id)
    with tempfile.TemporaryDirectory() as folder:
        paths: list[Path] = []
        chunk: list[Transaction] = []
        for item in items:
            chunk.append(item)
            if len(chunk) == chunk_size:
                paths.append(_spill(Path(folder), len(paths), chunk, key))
                chunk = []
        if not paths:
            yield from sorted(chunk, key=key, reverse=True)
            return
        if chunk:
            paths.append(_spill(Path(folder), len(paths), chunk, key))
        with ExitStack() as stack:
            streams = [stack.enter_context(path.open("r", encoding="utf-8")) for path in paths]
            iterators = ((Transaction.from_record(json.loads(line)) for line in stream) for stream in streams)
            yield from heapq.merge(*iterators, key=key, reverse=True)


def _spill(folder: Path, number: int, chunk: list[Transaction], key: Callable[[Transaction], tuple[str, str]]) -> Path:
    path = folder / f"{number}.jsonl"
    with path.open("w", encoding="utf-8") as output:
        for item in sorted(chunk, key=key, reverse=True):
            write_row(output, transaction_row(item))
    return path
