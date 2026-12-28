# 용돈 기입장

터미널에서 거래를 기록하고 월별 지출을 확인하는 프로그램입니다. Python 3.10 이상에서 실행하며 별도 설치는 필요하지 않습니다.

## 시작하기

`B2-1` 폴더에서 실행합니다. 카테고리를 먼저 등록해야 거래를 추가할 수 있습니다.

```bash
cd B2-1
python3 -m budget_app category add --name food
python3 -m budget_app add
python3 -m budget_app list
```

`add`를 실행하면 날짜, 수입·지출 구분, 카테고리, 금액, 메모, 태그를 차례로 묻습니다. 명령별 옵션은 `--help`에서 확인할 수 있습니다.

## 명령어

| 작업 | 예시 |
| --- | --- |
| 거래 추가 | `python3 -m budget_app add` |
| 최신순 목록 | `python3 -m budget_app list --limit 10` |
| 검색 | `python3 -m budget_app search --category food --from 2024-01-01 --to 2024-01-31` |
| 월 요약 | `python3 -m budget_app summary --month 2024-01 --top 3` |
| 예산 설정 | `python3 -m budget_app budget set --month 2024-01 --amount 500000` |
| 거래 수정 | `python3 -m budget_app update --id TX-실제ID --amount 12000` |
| 거래 삭제 | `python3 -m budget_app delete --id TX-실제ID` |
| 카테고리 추가 | `python3 -m budget_app category add --name food` |
| 카테고리 목록 | `python3 -m budget_app category list` |
| 카테고리 삭제 | `python3 -m budget_app category remove --name food` |
| CSV 내보내기 | `python3 -m budget_app export --out january.csv --month 2024-01` |
| CSV 가져오기 | `python3 -m budget_app import --from january.csv` |

`update`는 `--date`, `--type`, `--category`, `--amount`, `--memo`, `--tags` 중 바꿀 값만 지정합니다. 메모나 태그는 `--memo ''`, `--tags ''`로 지울 수 있습니다.

`search`에는 `--type`, `--q`(메모), `--tag`도 사용할 수 있습니다. 조건을 여러 개 쓰면 모두 만족하는 거래만 나옵니다.

`export`에는 `--month` 또는 날짜 범위(`--from`, `--to`)가 필요합니다. `category add`와 `category remove`는 `--name`을 생략하면 이름을 묻습니다. 거래에 쓰인 카테고리는 삭제할 수 없습니다.

## 저장 파일

실행하면 현재 폴더의 `data/`에 아래 파일이 생깁니다. 다른 위치를 쓰려면 명령 **앞에** `--data-dir`을 지정하세요.

```bash
python3 -m budget_app --data-dir ./my-data list
```

| 파일 | 저장 내용 |
| --- | --- |
| `transactions.jsonl` | 거래 ID, 날짜, 구분, 카테고리, 금액, 메모, 태그 |
| `categories.jsonl` | 카테고리 이름 |
| `budgets.jsonl` | 월별 예산 |

각 파일은 UTF-8 JSONL 형식입니다. 거래의 태그를 배열로 저장할 수 있고, 파일을 한 줄씩 읽기 쉬워 내부 저장 형식으로 선택했습니다. `data/`는 Git에 포함되지 않습니다.

## CSV 가져오기·내보내기

CSV 파일은 UTF-8이며 첫 줄에 아래 헤더가 필요합니다. `memo`와 `tags`는 컬럼을 두되 값은 비워도 됩니다. 태그 여러 개는 쉼표로 구분하고 CSV 규칙에 따라 따옴표로 감쌉니다.

```csv
date,type,category,amount,memo,tags
2024-01-15,expense,food,15000,점심,"meal,home"
```

- `date`: `YYYY-MM-DD`
- `type`: `income` 또는 `expense`
- `category`: 이미 등록된 이름
- `amount`: 1 이상의 정수

가져오는 파일에 잘못된 행이 있으면 행 번호와 오류를 보여 주고, 그 파일의 거래는 하나도 반영하지 않습니다. 정상적으로 가져온 거래에는 새 ID가 붙습니다.

## 파일 구성

| 경로 | 역할 |
| --- | --- |
| `budget_app/model.py` | 거래 데이터와 입력값 검사 |
| `budget_app/storage.py` | JSONL 읽기·쓰기와 거래 정렬 |
| `budget_app/service.py` | 거래 처리, 검색, 요약, CSV |
| `budget_app/cli.py` | 명령어, 대화형 입력, 출력 |
| `budget_app/__main__.py` | 실행 진입점 |
| `tests/test_app.py` | 자동 테스트 |
| `docs/` | 실행 로그와 출력 이미지 |

거래 파일은 한 줄씩 읽습니다. 목록과 검색은 날짜순으로 보여 주기 위해 1,000건씩 정렬한 뒤 병합합니다. 수정·삭제는 임시 파일에 새 내용을 쓴 다음 기존 파일을 교체합니다. 한 명이 사용하는 로컬 프로그램을 기준으로 만들었으며 동시 실행을 위한 파일 잠금은 없습니다.

## 실행 확인

```bash
python3 -m unittest discover -s tests -v
```

테스트 5개가 모두 통과했습니다. 거래 추가부터 삭제까지의 흐름, 재실행 후 데이터 유지, CSV 왕복, 잘못된 입력과 파일 오류를 확인했습니다. [테스트 결과](docs/test-results.txt)와 [CLI 실행 기록](docs/cli-session.txt)에 실제 출력을 남겼습니다. 실행 기록에 나온 임시 경로는 확인 후 삭제했습니다.

![월 요약 실행 화면](docs/summary-capture.svg)

![오류 출력 화면](docs/error-capture.svg)
