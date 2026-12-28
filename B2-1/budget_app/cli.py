"""대화형 입력과 명령줄 출력."""

from __future__ import annotations

import argparse
from functools import wraps
from pathlib import Path
import sys
from typing import Callable, Iterable

from .model import AppError, Transaction
from .service import BudgetService
from .storage import Repository


class FriendlyParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise AppError(f"명령어 인자가 올바르지 않습니다: {message}", "--help로 사용법을 확인하세요.")


def handle_errors(func: Callable[[list[str] | None], int]) -> Callable[[list[str] | None], int]:
    """모든 명령에서 공통으로 사용할 오류 출력과 종료 코드."""
    @wraps(func)
    def wrapper(argv: list[str] | None = None) -> int:
        try:
            return func(argv)
        except AppError as exc:
            print(f"[오류] {exc}", file=sys.stderr)
            print(f"[힌트] {exc.hint}", file=sys.stderr)
        except (OSError, UnicodeError) as exc:
            print(f"[오류] 파일 또는 입력을 처리할 수 없습니다: {exc}", file=sys.stderr)
            print("[힌트] 경로, 파일 권한, UTF-8 인코딩을 확인하세요.", file=sys.stderr)
        except (EOFError, KeyboardInterrupt):
            print("[오류] 입력이 중단되었습니다.", file=sys.stderr)
            print("[힌트] 명령을 다시 실행하고 필요한 값을 입력하세요.", file=sys.stderr)
        return 1
    return wrapper


def parser() -> FriendlyParser:
    root = FriendlyParser(prog="python -m budget_app", description="파일 기반 용돈 기입장")
    root.add_argument("--data-dir", type=Path, default=Path("data"), help="JSONL 저장 폴더 (기본: ./data)")
    commands = root.add_subparsers(dest="command", required=True, parser_class=FriendlyParser)

    commands.add_parser("add", help="대화형 거래 추가")
    listing = commands.add_parser("list", help="날짜 최신순 거래 목록")
    listing.add_argument("--limit", type=int, default=20)

    search = commands.add_parser("search", help="조건별 거래 검색")
    search.add_argument("--from", dest="start")
    search.add_argument("--to", dest="end")
    search.add_argument("--category")
    search.add_argument("--type")
    search.add_argument("--q")
    search.add_argument("--tag")

    summary = commands.add_parser("summary", help="월별 합계와 예산")
    summary.add_argument("--month", required=True)
    summary.add_argument("--top", type=int, default=3)

    update = commands.add_parser("update", help="옵션 방식 거래 수정")
    update.add_argument("--id", required=True)
    for name in ("date", "type", "category", "amount", "memo", "tags"):
        update.add_argument(f"--{name}")

    delete = commands.add_parser("delete", help="거래 삭제")
    delete.add_argument("--id", required=True)

    budget = commands.add_parser("budget", help="월별 예산")
    budget_commands = budget.add_subparsers(dest="budget_command", required=True, parser_class=FriendlyParser)
    budget_set = budget_commands.add_parser("set", help="월 예산 설정")
    budget_set.add_argument("--month", required=True)
    budget_set.add_argument("--amount", required=True)

    category = commands.add_parser("category", help="카테고리 관리")
    category_commands = category.add_subparsers(dest="category_command", required=True, parser_class=FriendlyParser)
    category_add = category_commands.add_parser("add", help="카테고리 추가")
    category_add.add_argument("--name", help="생략하면 대화형 입력")
    category_commands.add_parser("list", help="카테고리 목록")
    category_remove = category_commands.add_parser("remove", help="카테고리 삭제")
    category_remove.add_argument("--name", help="생략하면 대화형 입력")

    importing = commands.add_parser("import", help="CSV 거래 가져오기")
    importing.add_argument("--from", dest="source", type=Path, required=True)
    exporting = commands.add_parser("export", help="조건별 CSV 내보내기")
    exporting.add_argument("--out", type=Path, required=True)
    exporting.add_argument("--month")
    exporting.add_argument("--from", dest="start")
    exporting.add_argument("--to", dest="end")
    return root


def print_item(item: Transaction) -> None:
    print(f"{item.id} | {item.date} | {item.type} | {item.category} | {item.amount} | {item.memo} | {','.join(item.tags)}")


def print_items(items: Iterable[Transaction]) -> None:
    count = 0
    for item in items:
        print_item(item)
        count += 1
    if count == 0:
        print("데이터 없음")


@handle_errors
def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    service = BudgetService(Repository(args.data_dir))

    if args.command == "add":
        item = service.add(
            input("날짜(YYYY-MM-DD): "), input("타입(income/expense): "),
            input("카테고리: "), input("금액(양수 정수): "),
            input("메모(선택): "), input("태그(쉼표 구분, 선택): "),
        )
        print(f"[저장 완료] id={item.id}")
    elif args.command == "list":
        print_items(service.list(args.limit))
    elif args.command == "search":
        print_items(service.search(args.start, args.end, args.category, args.type, args.q, args.tag))
    elif args.command == "summary":
        result = service.summary(args.month, args.top)
        if result.count == 0:
            print("데이터 없음")
        print(f"총 수입: {result.income}원")
        print(f"총 지출: {result.expense}원")
        print(f"잔액: {result.income - result.expense}원")
        if result.budget is not None:
            print(f"예산: {result.budget}원 (사용률 {result.expense / result.budget * 100:.1f}%)")
            if result.expense > result.budget:
                print("[경고] 예산 초과")
        print(f"카테고리별 지출 TOP {args.top}")
        for number, (name, amount) in enumerate(result.categories, 1):
            print(f"{number}) {name} {amount}원")
    elif args.command == "update":
        values = {name: getattr(args, name) for name in ("date", "type", "category", "amount", "memo", "tags") if getattr(args, name) is not None}
        item = service.update(args.id, values)
        print(f"[수정 완료] id={item.id}")
    elif args.command == "delete":
        service.delete(args.id)
        print(f"[삭제 완료] id={args.id}")
    elif args.command == "budget":
        amount = service.set_budget(args.month, args.amount)
        print(f"[저장 완료] {args.month} 예산 {amount}원")
    elif args.command == "category":
        if args.category_command == "add":
            name = service.add_category(args.name if args.name is not None else input("카테고리명: "))
            print(f"[저장 완료] category={name}")
        elif args.category_command == "list":
            names = service.repo.list_categories()
            print("\n".join(f"- {name}" for name in names) if names else "데이터 없음")
        else:
            name = args.name if args.name is not None else input("삭제할 카테고리명: ")
            service.remove_category(name)
            print(f"[삭제 완료] category={name}")
    elif args.command == "import":
        count = service.import_csv(args.source)
        print(f"[완료] imported={count}, skipped=0")
    elif args.command == "export":
        count = service.export_csv(args.out, args.month, args.start, args.end)
        print(f"[완료] {args.out} ({count} records)")
    return 0
