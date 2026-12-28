"""거래 모델과 입력 검증."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
import re


class AppError(Exception):
    """사용자에게 원인과 해결 방법을 함께 보여 줄 오류."""

    def __init__(self, message: str, hint: str) -> None:
        super().__init__(message)
        self.hint = hint


def valid_date(value: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise AppError("날짜 형식이 올바르지 않습니다.", "YYYY-MM-DD 형식으로 입력하세요.")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise AppError("존재하지 않는 날짜입니다.", "실제 달력 날짜를 입력하세요.") from exc
    return value


def valid_month(value: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}", value):
        raise AppError("월 형식이 올바르지 않습니다.", "YYYY-MM 형식으로 입력하세요.")
    valid_date(value + "-01")
    return value


def positive_int(value: str, label: str = "금액") -> int:
    try:
        number = int(value) if re.fullmatch(r"\d+", value) else 0
    except ValueError:
        number = 0
    if number <= 0:
        raise AppError(f"{label}은 양수 정수여야 합니다.", f"{label}에 1 이상의 정수를 입력하세요.")
    return number


def valid_type(value: str) -> str:
    if value not in ("income", "expense"):
        raise AppError("거래 타입이 올바르지 않습니다.", "income 또는 expense를 입력하세요.")
    return value


def valid_name(value: str) -> str:
    name = value.strip()
    if not name:
        raise AppError("카테고리 이름이 비어 있습니다.", "카테고리 이름을 입력하세요.")
    return name


def parse_tags(value: str) -> tuple[str, ...]:
    return tuple(tag.strip() for tag in value.split(",") if tag.strip())


@dataclass(frozen=True)
class Transaction:
    id: str
    date: str
    type: str
    category: str
    amount: int
    memo: str = ""
    tags: tuple[str, ...] = ()

    @classmethod
    def from_record(cls, row: dict[str, object]) -> Transaction:
        try:
            tags = row.get("tags", [])
            if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
                raise ValueError("tags")
            item = cls(
                id=str(row["id"]),
                date=str(row["date"]),
                type=str(row["type"]),
                category=str(row["category"]),
                amount=int(row["amount"]),
                memo=str(row.get("memo", "")),
                tags=tuple(tags),
            )
            valid_date(item.date)
            valid_type(item.type)
            positive_int(str(item.amount))
            valid_name(item.category)
            return item
        except (KeyError, TypeError, ValueError, AppError) as exc:
            raise AppError("저장된 거래 데이터가 손상되었습니다.", "transactions.jsonl을 확인하세요.") from exc

    def updated(self, changes: dict[str, object]) -> Transaction:
        return replace(self, **changes)
