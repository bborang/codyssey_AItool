"""거래 규칙, 검색, 월별 집계와 CSV 입출력."""

from __future__ import annotations

import csv
from dataclasses import dataclass
import os
from pathlib import Path
import tempfile
import time
from typing import Iterator
from uuid import uuid4

from .model import AppError, Transaction, parse_tags, positive_int, valid_date, valid_month, valid_name, valid_type
from .storage import Repository, newest_first


CSV_COLUMNS = ("date", "type", "category", "amount", "memo", "tags")


@dataclass(frozen=True)
class Summary:
    income: int
    expense: int
    categories: list[tuple[str, int]]
    budget: int | None
    count: int


class BudgetService:
    """CLI와 파일 저장소 사이에서 업무 규칙을 적용한다."""

    def __init__(self, repo: Repository) -> None:
        self.repo = repo

    def _category(self, value: str) -> str:
        name = valid_name(value)
        if name not in self.repo.list_categories():
            raise AppError(f"등록되지 않은 카테고리: {name}", "category add로 먼저 등록하세요.")
        return name

    def _new(self, date: str, type: str, category: str, amount: str, memo: str, tags: str) -> Transaction:
        return Transaction(
            id=f"TX-{time.time_ns()}-{uuid4().hex[:8]}",
            date=valid_date(date), type=valid_type(type),
            category=self._category(category), amount=positive_int(amount),
            memo=memo, tags=parse_tags(tags),
        )

    def add(self, date: str, type: str, category: str, amount: str, memo: str, tags: str) -> Transaction:
        item = self._new(date, type, category, amount, memo, tags)
        self.repo.append(item)
        return item

    def update(self, transaction_id: str, values: dict[str, str]) -> Transaction:
        original = self.repo.find(transaction_id)
        if original is None:
            raise AppError("해당 id의 거래가 없습니다.", "list 또는 search에서 id를 확인하세요.")
        if not values:
            raise AppError("수정할 필드가 없습니다.", "--date, --amount 등 변경할 옵션을 지정하세요.")
        changes: dict[str, object] = {}
        for field, value in values.items():
            if field == "date":
                changes[field] = valid_date(value)
            elif field == "type":
                changes[field] = valid_type(value)
            elif field == "category":
                changes[field] = self._category(value)
            elif field == "amount":
                changes[field] = positive_int(value)
            elif field == "tags":
                changes[field] = parse_tags(value)
            elif field == "memo":
                changes[field] = value
        item = original.updated(changes)
        self.repo.change(transaction_id, item)
        return item

    def delete(self, transaction_id: str) -> None:
        self.repo.change(transaction_id, None)

    def list(self, limit: int) -> Iterator[Transaction]:
        if limit <= 0:
            raise AppError("조회 개수가 올바르지 않습니다.", "--limit에 1 이상의 정수를 입력하세요.")
        for number, item in enumerate(newest_first(self.repo.iter_transactions())):
            if number >= limit:
                break
            yield item

    def search(self, start: str | None, end: str | None, category: str | None,
               type: str | None, query: str | None, tag: str | None) -> Iterator[Transaction]:
        if start:
            valid_date(start)
        if end:
            valid_date(end)
        if start and end and start > end:
            raise AppError("검색 기간이 거꾸로 지정되었습니다.", "--from 날짜를 --to 이전으로 입력하세요.")
        if type:
            valid_type(type)

        def matches() -> Iterator[Transaction]:
            for item in self.repo.iter_transactions():
                if start and item.date < start or end and item.date > end:
                    continue
                if category and item.category != category or type and item.type != type:
                    continue
                if query and query.casefold() not in item.memo.casefold():
                    continue
                if tag and tag not in item.tags:
                    continue
                yield item
        yield from newest_first(matches())

    def summary(self, month: str, top: int) -> Summary:
        valid_month(month)
        if top <= 0:
            raise AppError("TOP 개수가 올바르지 않습니다.", "--top에 1 이상의 정수를 입력하세요.")
        income = expense = count = 0
        totals: dict[str, int] = {}
        for item in self.repo.iter_transactions():
            if item.date[:7] != month:
                continue
            count += 1
            if item.type == "income":
                income += item.amount
            else:
                expense += item.amount
                totals[item.category] = totals.get(item.category, 0) + item.amount
        categories = sorted(totals.items(), key=lambda pair: (-pair[1], pair[0]))[:top]
        return Summary(income, expense, categories, self.repo.get_budget(month), count)

    def set_budget(self, month: str, amount: str) -> int:
        valid_month(month)
        number = positive_int(amount)
        self.repo.set_budget(month, number)
        return number

    def add_category(self, name: str) -> str:
        name = valid_name(name)
        names = self.repo.list_categories()
        if name in names:
            raise AppError(f"이미 등록된 카테고리: {name}", "다른 이름을 입력하세요.")
        self.repo.save_categories([*names, name])
        return name

    def remove_category(self, name: str) -> None:
        name = valid_name(name)
        names = self.repo.list_categories()
        if name not in names:
            raise AppError(f"없는 카테고리: {name}", "category list에서 이름을 확인하세요.")
        if any(item.category == name for item in self.repo.iter_transactions()):
            raise AppError(f"사용 중인 카테고리는 삭제할 수 없습니다: {name}", "거래의 카테고리를 수정하거나 삭제한 뒤 다시 시도하세요.")
        self.repo.save_categories(item for item in names if item != name)

    def import_csv(self, source: Path) -> int:
        # 모든 행을 먼저 검증한다. 한 행이라도 실패하면 거래 파일은 바뀌지 않는다.
        items: list[Transaction] = []
        try:
            with source.open("r", encoding="utf-8-sig", newline="") as file:
                reader = csv.DictReader(file, strict=True)
                if reader.fieldnames is None or set(reader.fieldnames) != set(CSV_COLUMNS) or len(reader.fieldnames) != len(CSV_COLUMNS):
                    raise AppError("CSV 헤더가 올바르지 않습니다.", "date,type,category,amount,memo,tags 컬럼을 사용하세요.")
                for row_number, row in enumerate(reader, 2):
                    if None in row or any(row[name] is None for name in CSV_COLUMNS):
                        raise AppError(f"CSV {row_number}행의 컬럼 수가 올바르지 않습니다.", "헤더와 각 행의 컬럼 수를 맞추세요.")
                    try:
                        items.append(self._new(
                            row["date"], row["type"], row["category"], row["amount"],
                            row["memo"], row["tags"],
                        ))
                    except AppError as exc:
                        raise AppError(f"CSV {row_number}행: {exc}", exc.hint) from exc
        except csv.Error as exc:
            raise AppError(f"CSV 형식을 읽을 수 없습니다: {exc}", "따옴표와 쉼표 구분을 확인하세요.") from exc
        if items:
            self.repo.append_many(items)
        return len(items)

    def export_csv(self, output: Path, month: str | None, start: str | None, end: str | None) -> int:
        if not month and not start and not end:
            raise AppError("내보내기 조건이 없습니다.", "--month 또는 --from/--to를 지정하세요.")
        if month:
            valid_month(month)
        if start:
            valid_date(start)
        if end:
            valid_date(end)
        if start and end and start > end:
            raise AppError("내보내기 기간이 거꾸로 지정되었습니다.", "--from 날짜를 --to 이전으로 입력하세요.")
        if output.resolve() in (self.repo.transactions.resolve(), self.repo.categories.resolve(), self.repo.budgets.resolve()):
            raise AppError("저장 데이터 파일에는 내보낼 수 없습니다.", "다른 CSV 경로를 지정하세요.")
        temporary: Path | None = None
        count = 0
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=output.parent, delete=False) as file:
                temporary = Path(file.name)
                writer = csv.DictWriter(file, fieldnames=CSV_COLUMNS)
                writer.writeheader()
                for item in self.search(start, end, None, None, None, None):
                    if month and item.date[:7] != month:
                        continue
                    writer.writerow({
                        "date": item.date, "type": item.type, "category": item.category,
                        "amount": item.amount, "memo": item.memo, "tags": ",".join(item.tags),
                    })
                    count += 1
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, output)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return count
