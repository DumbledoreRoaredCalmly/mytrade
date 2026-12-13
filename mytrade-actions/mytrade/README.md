# mytrade (private)

Notion **My Trading Log**의 보유주식과 본문을 매매일기·매매일지 DB에 맞춰 자동 갱신한다.
가격은 FinanceDataReader(`requirements.txt`의 `finance-datareader`)로 조회한다.

매시 30분에 GitHub Actions 하나가 무조건 매매일지 전체를 다시 읽어 재계산하고 가격을 재조회한다.
바로 반영하려면 Actions 화면에서 Run workflow를 누른다.

## 처음 한 번 설정
1. Notion 설정에서 내부 통합(integration)을 만들고 토큰을 복사한다.
   권한은 콘텐츠 읽기·업데이트·삽입이 필요하다.
2. My Trading Log 페이지의 `⋯` 메뉴에서 그 통합을 연결한다.
3. GitHub에 **Private** 저장소 `mytrade`를 만들고 이 폴더 전체(`.github` 포함)를 올린다.
4. 저장소 Settings → Secrets and variables → Actions에 `NOTION_TOKEN`을 등록한다.
5. Actions 탭 → sync-trading-log → Run workflow.

## 동작
| 대상 | 방식 |
| --- | --- |
| 매매일기·매매일지 DB | 읽기 전용 (코드에서 쓰기 요청 차단) |
| 보유주식 DB | 없으면 생성, 열 점검 후 행 갱신 |
| 상단 두 줄 | 현재가 기준 총평가금액·총수익·총수익률, 갱신 시각(KST) |
| 최근 일기 | 날짜가 가장 최근인 일기와 거기 연결된 매매일지 |
| 보유주식 표 | 일기 섹션 아래. 표는 유지하고 행만 갱신 |

- 보유주식은 매번 전체 매매기록으로 다시 계산한다. 새 기록은 가중평균·차감 규칙대로
  반영되고, 기록을 고치거나 지워도 일치하며, 중복 반영이 없다.
- 매매일지에는 `매매일기` 관계를 지정해야 해당 일기 표에 나온다. 보유주식 계산에는 관계가 없어도 반영된다.
- 매도수량이 보유수량보다 많으면 아무것도 쓰지 않고 실패한다.
- 수익 = 평가금액 − 매입가×보유수량, 수익률 = 수익 ÷ (매입가×보유수량) × 100.
  총수익률 = 총수익 ÷ 총매입금액 × 100.
- 가격 조회에 실패하면 직전 평가단가를 유지하고, 직전 값도 없으면 중단한다.
  해외 종목은 USD로 보고 원화로 환산한다. 단가는 원화로 기록한다.
- 본문의 상단 두 줄, 일기 섹션, 보유주식 표는 프로그램이 덮어쓴다. 직접 고치지 말고 DB를 고친다.

## 로컬 실행 / 테스트
    pip install -r requirements.txt
    NOTION_TOKEN=... python -m mytrade.main
    python -m unittest -v

## 분류별 비율 차트
- 분류별 평가금액을 합산한 파이 차트 + 표를 `chart.png` 한 장으로 만들어 public 저장소 `mychart`에 올리고,
  Notion 페이지의 '🥧 분류별 비율' 섹션에 링크한다.
- Secret `MYCHART_TOKEN`: `mychart` 저장소만 선택한 fine-grained token, Contents 읽기·쓰기.
- public 저장소이므로 차트의 금액과 비율은 누구나 볼 수 있다.
