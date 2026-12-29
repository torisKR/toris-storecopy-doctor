# 토리스 스토어 카피 닥터

Google Play와 App Store에 등록할 앱·게임의 소개 문구를 로컬에서 점검하는 오픈소스입니다. 스토어에 등록하기 전에 누락된 언어·필드, 길이 예산 초과, 한 줄 입력의 줄바꿈, 의도한 앱 이름 일치 여부를 확인할 수 있습니다.

[영문 README](../README.md) · [검사 규칙과 공식 출처](PROFILE.md)

**실제 스토어 승인 검사기가 아닙니다.** 계정, API 키, 앱 업로드 또는 심사 제출이 필요하지 않습니다. 스토어 정책 준수, 심사 합격, 검색 순위는 보장하지 않습니다. 원본 문구를 자동으로 수정하지도 않습니다.

## 시작하기

Python 3.9 이상에서 저장소 루트로 이동해 실행하세요. 별도 패키지 설치가 필요하지 않습니다.

```sh
python -B -m storecopy_doctor check examples/clean.json
python -B -m storecopy_doctor check examples/findings.json --output json
```

첫 번째 예시는 등록 문구 4개 언어 항목, 입력 필드 16개를 검사해 발견 사항이 없으므로 종료 코드 0입니다. 두 번째 예시는 31 코드 포인트 앱 이름, 102바이트 키워드, Google Play `ko-KR` 누락 등을 포함해 발견 사항 10개, 종료 코드 1입니다. 모두 가상의 앱 문구입니다.

직접 작성한 파일을 검사할 때는 아래처럼 실행합니다.

```sh
python -B -m storecopy_doctor check my-store-copy.json
```

`--output text`(기본값)는 사람이 읽기 쉬운 결과, `--output json`은 CI나 다른 로컬 도구에서 읽기 위한 결과입니다. 시각적인 검토가 필요하다면 HTML 보고서를 명시적으로 선택하여 브라우저에서 로컬로 열어 보세요.

```sh
python -B -m storecopy_doctor check examples/findings.json --output html > ../storecopy-report.html
```

HTML에는 동일한 발견 사항과 모든 입력 필드의 측정값·로컬 예산이 표시됩니다. 좁은 화면에 대응하는 표, 키보드로 이동할 수 있는 섹션 링크, 밝은/어두운 모드와 인쇄 화면을 제공하며 스크립트나 외부 리소스는 없습니다. 원본 문구·경로도 포함하지 않습니다. 스토어 설명에 붙여 넣는 HTML이 아니라 로컬 검토용 보고서이며 종료 코드의 의미는 그대로입니다. 도구는 원본을 수정하지 않고 표준 출력에만 보고서를 표시합니다.

## 스프레드시트 검토용 CSV

여러 스토어·언어의 등록 문구 예산과 발견 사항을 표에서 검토하려면 단일 검사에서 **메타데이터 전용** CSV를 명시적으로 선택하세요.

```sh
python -B -m storecopy_doctor check examples/findings.json --output csv > review.csv
python -B -m storecopy_doctor check-files examples/files/config.json --output csv > file-review.csv
```

기존 로컬 종료 코드는 유지됩니다(첫 번째 예시는 의도적으로 1). 도구는 표준 출력에만 쓰지만 셸 리디렉션 사용 시 오류에도 빈 파일이 만들어질 수 있으므로, 종료 코드 0/1에서만 파일을 원자적으로 보관하려면 아래 CI 래퍼를 사용하세요. CSV는 검토용 내보내기 형식이며 초안 입력 또는 스토어 업로드 형식이 아닙니다.

고정 CSV 스키마 버전 1은 BOM 없는 UTF-8의 ASCII 부분집합이며 LF 줄 끝을 사용합니다. 헤더 하나, 기존 요약 개수를 담은 `summary` 행 하나, 기존 JSON의 모든 필드 측정 `field` 행, 정렬된 모든 발견 사항 식별자 `finding` 행이 순서대로 포함됩니다. `record_type`으로 행 종류를 필터링할 수 있습니다. 각 행에 보고서 프로필·스키마·상태와 스토어 승인 미확인 여부가 표시됩니다. 필드 행은 필수·입력·공백 여부 및 `field_state`(present/blank/absent), 코드 포인트·UTF-16 단위·UTF-8 바이트, 로컬 예산 단위 및 최소·최대값을 포함합니다. 발견 사항 행에는 코드, 스토어, 언어, 필드, 비교 대상 스토어/언어가 있고 검토를 위해 해당 필드의 측정값도 반복합니다. 누락된 언어는 `listing_missing`, 필드 측정값은 비어 있습니다. 요약 개수를 참조하거나 행 종류를 먼저 필터링하고, 발견 사항 행의 반복된 측정값을 별도 필드로 합산하지 마세요.

셀은 영문자로 시작하는 고정 또는 검증된 ASCII 식별자 토큰, 음수가 아닌 정수, `true`/`false`, 적용되지 않거나 측정하지 않은 비어 있는 값만 허용합니다. 원문, 입력 경로, 자유 형식 진단 문구 또는 수식처럼 해석될 수 있는 셀을 출력하지 않습니다. 안전하게 표현할 수 없는 예상 밖 메타데이터는 식별자를 변형하거나 임의로 이스케이프하지 않고 전체 출력 전에 거부합니다. 스프레드시트 자동 값 변환을 피하려면 UTF-8 및 쉼표 구분 가져오기에서 식별자 열을 텍스트로 지정하세요. 도구는 수식을 실행하거나 각 스프레드시트 동작을 보장하지 않으며, 자세한 진단 및 자료형 보존에는 JSON을 권장합니다.

CSV는 `check`와 `check-files`에서만 지원합니다. 비교와 비교 게이트는 기존 텍스트/JSON으로 유지되며 기본 출력·JSON·텍스트·HTML도 변경되지 않습니다.

## 오프라인 Python 단일 파일 만들기

팀에서 소스 폴더를 매번 함께 들고 다니지 않고 단일 파일로 실행하려면 신뢰할 수 있는 StoreCopy Doctor 소스에서 직접 `.pyz`를 만드세요.

```sh
mkdir -p dist
python -B scripts/build_zipapp.py --output dist/storecopy-doctor.pyz
python -B dist/storecopy-doctor.pyz --version
python -B dist/storecopy-doctor.pyz check examples/clean.json --output json
```

실행 환경에는 Python 3.9 이상이 필요합니다. 네이티브 실행 파일이나 설치 프로그램, 서명된 배포본 또는 호스팅 릴리스가 아닙니다. 기존 `check`, `check-files`, `compare`, `compare-files`, `plan-fastlane`, 선택형 비교 게이트와 보고서 형식·종료 코드를 그대로 사용합니다. 실제 실행 폴더에서 자신의 로컬 초안 경로를 지정하세요. 예시 초안이나 CI 래퍼는 아카이브에 포함되지 않습니다.

```sh
python -B /path/to/storecopy-doctor.pyz compare before.json after.json --fail-on new-or-worsened --output json
```

- 빌더는 명시적으로 허용한 9개 런타임 소스 모듈, MIT 라이선스와 고정 진입점만 포함합니다. 패키지 코드 실행, 폴더 자동 탐색, 패키지 설치나 외부 조회를 하지 않습니다. 설정 파일, 예시, 보고서, 캐시, 자격 증명, 체크아웃 메타데이터도 복사하지 않습니다. 신뢰할 수 있고 변경되지 않는 소스를 사용하세요. 허용 목록의 소스 바이트는 그대로 포함하며 콘텐츠 검사나 출처 인증을 대신하지 않습니다.
- 고정된 ZIP 날짜, 정렬된 ASCII 파일명, 일반 파일 메타데이터, 무압축 저장 방식으로 만듭니다. 동일한 소스 바이트를 사용하면 검증한 Python 런타임 간에도 결과 바이트가 같습니다. 줄바꿈 변환 또는 소스 수정으로 입력 바이트가 달라지면 아카이브도 달라집니다. 생성된 `.pyz`는 Git에서 무시하며 커밋하지 않습니다.
- 출력은 명시적 새 `.pyz` 파일 하나입니다. 소문자 확장자, 영문·숫자·밑줄·하이픈·점으로 최대 100자, 첫 글자는 영문 또는 숫자이며 Windows 예약 파일명은 금지합니다. 기존 일반 부모 폴더를 지정하고 상대 경로는 호출 폴더 기준입니다. 이미 존재하는 파일·폴더·링크는 덮어쓰지 않습니다. 소스는 링크되지 않은 일반 파일이어야 하며 파일당 1 MiB/총 4 MiB를 제한합니다.
- 완성된 아카이브를 메모리에서 만든 뒤 같은 출력 폴더의 임시 파일에 기록하고 배타적 하드링크로 공개합니다. 일반 하드링크를 지원하는 파일시스템(일반적인 Linux/macOS/NTFS 등)이 필요합니다. 지원하지 않으면 덮어쓰기 방식으로 대체하지 않고 종료 코드 2입니다. 검사 중 변경되지 않는 신뢰한 폴더를 사용하세요. 적대적 파일시스템 변경을 위한 샌드박스는 아닙니다. 파일시스템 오류 시 자신의 임시 파일 정리를 시도하며, 완전한 바이트를 기록한 뒤에만 최종 파일명을 생성합니다. 동시에 같은 이름으로 실행해도 먼저 만들어진 파일을 덮어쓰지 않습니다.
- 빌드 생성 성공은 0, 거부 또는 실패는 2입니다. 아카이브의 검사 명령은 기존 CLI의 0/1/2 계약을 유지합니다. 공유하거나 실행하기 전에 신뢰한 소스와 아카이브 바이트를 별도 확인하세요. 로컬 파일 빌드 자체는 업로드·릴리스·스토어 제출 또는 승인 작업이 아닙니다.

## 기존 텍스트 파일 검사

프로젝트에서 이미 스토어 문구를 개별 텍스트 파일로 관리한다면 원문을 JSON에 다시 붙여 넣지 않고 명시적 파일 매핑으로 검사할 수 있습니다.

```sh
python -B -m storecopy_doctor check-files examples/files/config.json
python -B -m storecopy_doctor check-files examples/files/config.json --output json
python -B -m storecopy_doctor check-files examples/files/config.json --output html
```

[가상의 한영 예시](../examples/files/config.json)는 8개 텍스트 파일로 Google Play와 App Store의 언어별 등록 항목 4개, 입력 필드 14개, 명시적 이름 쌍 2개를 검사합니다. 발견 사항 0개이며 종료 코드 0입니다. 여러 필드에 같은 파일을 지정할 수도 있습니다. 특정 벤더의 자동 배포 디렉터리를 가져오는 기능은 아닙니다.

설정 파일은 `schema_version` 대신 `file_schema_version: 1`을 사용하며, 그 외 스토어·언어·필드·릴리스 유형·이름 쌍 구조는 기존 입력과 같습니다. 문구 대신 `"app_name": "ko/name.txt"`처럼 상대 경로를 지정합니다.

- 실행한 폴더가 아니라 설정 파일의 실제 부모 폴더를 기준으로 읽습니다. 각 경로 요소는 영문자·숫자·밑줄로 시작하고 그 외 영문자·숫자·밑줄·하이픈·점만 허용합니다. 구분자는 `/`, 전체 512자/최대 16개 요소/요소당 128자, 마지막 확장자는 대소문자 구분 없이 `.txt`입니다. 절대 경로, 점 경로 요소, Windows 예약 이름, 콜론, 역슬래시, 끝의 점이나 공백 및 와일드카드를 허용하지 않습니다.
- 신뢰할 수 있고 검사 중 변경되지 않는 로컬 폴더에서 사용하세요. 설정 파일 부모 아래의 링크·재분석 지점, 일반 파일이 아닌 입력, 하드링크된 텍스트 파일, 실제 폴더 경계를 벗어난 참조를 거부합니다. 검사 중 디렉터리가 변경되는 적대적 환경을 위한 보안 샌드박스는 아닙니다.
- 설정은 BOM 없는 UTF-8 JSON 최대 4 MiB, 각 텍스트는 BOM 없는 UTF-8 최대 256,000바이트 및 64,000 코드 포인트입니다. 참조한 텍스트의 총합은 최대 4 MiB이고 파일을 재사용하면 참조마다 합산합니다. 지정된 파일만 읽으며 폴더 탐색, 원격 조회나 파일 쓰기를 하지 않습니다.
- 줄바꿈·공백·Unicode 정규화를 자동으로 처리하지 않습니다. 한 줄 필드 끝의 줄바꿈도 발견 사항이므로 의도하지 않은 개행을 넣지 마세요. 빈 텍스트 파일은 공백 입력, 매핑 생략은 미입력입니다. 존재하지 않는 파일을 지정한 경우는 입력 오류입니다.
- 구성 구조와 모든 참조 경로 문법을 먼저 확인합니다. 나중에 읽는 파일에서 오류가 나도 부분 결과 없이 종료 코드 2입니다. 진단에는 검증한 스토어/언어/필드만 표시하고 원문과 파일 경로는 출력하지 않습니다.

기존 로컬 검사 정책·텍스트/JSON/HTML 및 선택형 CSV 보고서·종료 코드를 사용하며, 동일한 문구의 인라인 JSON과 파일 매핑의 검사는 같은 결과를 냅니다. `compare`는 인라인 초안 두 개, `compare-files`는 명시적 파일 매핑 두 개를 받습니다. 스토어의 디렉터리 형식 자동 탐색, 빌드, 배포, 심사 승인 판단은 하지 않습니다.

## 기존 Fastlane 문구 파일의 매핑 만들기

앱·게임 프로젝트에서 Fastlane의 일반적인 언어별 텍스트 폴더를 사용한다면 경로를 직접 나열하지 않고 StoreCopy 파일 매핑을 만들 수 있습니다. **로컬 파일 메타데이터만 확인하는 매핑 계획 도구**이며 Fastlane 실행이나 실제 배포 설정 가져오기는 아닙니다.

```sh
# 계획 설정과 동일한 폴더의 새 파일명을 선택하세요.
python -B -m storecopy_doctor plan-fastlane examples/fastlane/config.json > examples/fastlane/local-map.json
python -B -m storecopy_doctor check-files examples/fastlane/local-map.json --output json
```

[가상 한국어 게임 예시](../examples/fastlane/config.json)는 2개 등록 항목에 해당하는 텍스트 파일 9개를 매핑합니다. 이어서 검사하면 9개 입력 필드, 발견 사항 0개, 종료 코드 0입니다. 스프레드시트 검토가 필요하면 검사 명령에 `--output csv`를 사용하세요. 생성한 파일 매핑 자체는 JSON으로 유지합니다. [언어 누락 예시](../examples/fastlane/missing-locale.json)도 매핑 생성은 성공하지만, 실제 검사에서는 Google Play `en-US` 등록 항목 1개가 누락되어 종료 코드 1입니다.

계획 JSON은 `fastlane_schema_version: 1`, `stores`, 선택적 `name_pairs`를 사용합니다. 한 곳 또는 두 스토어, 스토어별 필수 언어 1~64개, 명시적 `metadata_path`를 입력하고 App Store에는 `release_type: "initial"` 또는 `"update"`를 꼭 지정하세요. 언어 라벨은 실제 폴더명이며 자동 변환이나 등록 가능 여부를 판단하지 않습니다. [정확한 구성 예시](../examples/fastlane/config.json)를 참고하세요.

| 로컬 필드 | Google Play 파일명 | App Store 파일명 |
| --- | --- | --- |
| app_name | title.txt | name.txt |
| short_description | short_description.txt | — |
| full_description | full_description.txt | — |
| description | — | description.txt |
| subtitle | — | subtitle.txt |
| keywords | — | keywords.txt |
| promotional_text | — | promotional_text.txt |
| whats_new | — | release_notes.txt |

[Fastlane supply 공식 안내](https://docs.fastlane.tools/actions/supply/), [Supply 필드 정의](https://github.com/fastlane/fastlane/blob/master/supply/lib/supply.rb), [Deliver 언어별 메타데이터 안내](https://docs.fastlane.tools/actions/deliver/#localized-metadata)의 일반 텍스트 파일 이름 중 현재 StoreCopy가 검사하는 범위만 지원합니다. Fastfile, Deliverfile, 자격 증명, 심사 정보, 기본 언어 대체값, 설정 덮어쓰기, 미지정 언어, 변경 이력, 이미지, 영상이나 URL은 읽지 않습니다. 비표준 구조는 직접 매핑을 작성하세요. 실제 Fastlane 설정 병합 결과나 스토어 등록 가능성을 재현하는 기능이 아닙니다.

- 명시한 메타데이터 루트는 계획 JSON의 실제 부모 아래 이미 존재하는 일반 상대 폴더여야 합니다. 생성할 전체 경로에 기존 파일 매핑 제한(최대 512자/16개 요소/요소당 128자)을 적용합니다. 루트 경로 오류, 링크·재분석 지점, 일반 파일이 아닌 항목, 하드링크된 텍스트 파일을 거부하며 폴더 검색이나 와일드카드를 사용하지 않습니다. 파일시스템의 기본 이름 조회 규칙을 따르므로 위 표의 파일명과 대소문자를 사용하세요. 계획 JSON에도 기존 BOM 없는 UTF-8 4 MiB 제한이 적용됩니다.
- 지정한 언어 폴더가 없으면 매핑만 제외하고 필수 언어 목록은 유지합니다. 존재하는 일반 언어 폴더는 지원 파일이 하나도 없어도 등록 항목으로 표시합니다. 지원 파일이 없는 필드는 생략하며 빈 파일은 매핑해 이후 검사에서 공백으로 측정합니다. 존재하지만 안전하지 않은 파일은 거부합니다. 미지원 파일은 검사하지 않습니다.
- 최대 128개 지정 언어 폴더와 576개 지원 파일 참조의 파일 메타데이터만 조회하며 문구 파일을 열거나 디코딩하지 않습니다. 파일 크기 정보는 기존 파일당 256,000바이트/총합 4 MiB 제한을 따릅니다. UTF-8 유효성, 코드 포인트, 문구 발견 사항은 별도 `check-files`로 확인해야 합니다.
- 출력은 정렬된 `file_schema_version: 1` JSON입니다. 일반 검사 보고서와 달리 의도적으로 선택된 상대 경로를 포함하지만 원문이나 절대 경로는 없습니다. 매핑을 저장할 때 계획 JSON의 실제 부모와 같은 폴더의 **새 파일명**을 쓰세요. 도구 자체는 파일을 쓰지 않습니다. 신뢰할 수 있고 변경되지 않는 로컬 폴더에서 사용하세요.
- 매핑 생성 성공은 종료 코드 0이며 문구 검사 성공을 뜻하지 않습니다. 잘못된 설정·경로·제한·출력 오류는 2이고 입력 실패에는 부분 매핑이 없습니다. 이 명령에는 보고서 형식이나 비교 게이트 옵션이 없습니다. 실제 문구 검사는 `check-files`, 비교는 명시적으로 생성한 매핑 두 개를 `compare-files`에 지정하세요. 계정 접근, 외부 조회, 빌드, 배포, 심사 승인 판단을 하지 않습니다.

## 수정 전·후 비교

두 버전의 로컬 초안 파일을 보관했다면 다음 명령으로 수정 전후의 측정값과 발견 사항을 비교할 수 있습니다.

```sh
python -B -m storecopy_doctor compare examples/findings.json examples/clean.json
python -B -m storecopy_doctor compare examples/findings.json examples/clean.json --output json
```

이 예시는 이전 발견 사항 10개, 이후 0개, 신규 0개, 사라진 사항 10개, 유지 0개입니다. 누락됐던 필수 언어 1개가 복구되고 필드 측정값 또는 입력 상태가 18개 중 12개에서 달라졌습니다. 이후 초안의 로컬 발견 사항이 없으므로 종료 코드 0이며, 인수 순서를 반대로 하면 1입니다. **기본 종료 코드 0/1은 이후 초안의 발견 사항 여부**만 뜻합니다. 2는 입력 오류, 비교 범위 불일치 또는 출력 오류입니다.

두 입력은 각각 기존 검사 규격과 4 MiB 제한을 따르는 명시적 UTF-8 JSON 초안이어야 합니다. 생성된 JSON 보고서나 폴더는 입력할 수 없습니다. 스토어 구성, 필수 언어 집합, 추가 입력 언어 집합, App Store의 실질적인 릴리스 유형, 명시적 이름 쌍 집합이 일치해야 합니다. 순서는 무관하며 App Store 릴리스 유형 생략과 `initial`, 이름 쌍 생략과 빈 목록은 로컬 검사상 같습니다. 범위가 바뀌면 부분 결과 없이 종료 코드 2와 불일치 유형을 표시하므로 각 초안을 별도로 검사하세요. 비교 범위 안에서는 필수 언어의 누락·복구도 비교할 수 있습니다.

- 언어별 입력 유무와 필드별 이전/이후 값의 입력 상태·길이 예산·코드 포인트·UTF-16 단위·UTF-8 바이트 수를 확인합니다. 등록 항목 자체가 없는 상태(`listing_missing`), 필드 미입력(`field_absent`), 공백 입력(`blank`), 값이 있는 입력(`present`)을 구분합니다.
- 길이 변화량은 이후에서 이전을 뺀 값입니다. 양쪽 값이 측정된 경우에만 계산하며 미입력을 0으로 처리하지 않습니다. 양쪽에 언어 항목 자체가 없으면 언어 행만 표시합니다.
- 발견 사항은 코드, 스토어, 언어, 필드 및 명시적 비교 대상 언어를 기준으로 신규·사라짐·유지를 구분합니다. 예산 초과량만 바뀌고 식별 기준이 같다면 유지되며, 두 진단의 세부 숫자로 변화를 확인할 수 있습니다.

비교는 텍스트(기본값)와 JSON 출력만 지원하고, 기존 단일 검사 명령의 출력은 그대로 유지됩니다. JSON의 `report_type`은 `comparison`이고, `findings.new`, `findings.removed`, `findings.retained`에 각 발견 사항이 들어갑니다. 측정 불가 값과 발견 사항의 이전 또는 이후 진단이 없는 경우는 `null`입니다.

**문구 자체의 차이 분석은 아닙니다.** 글자 수나 입력 상태가 같아도 문구가 달라졌을 수 있습니다. 수정 전후의 문구 일치·의미 비교, 원문 노출, 문구 해시, 입력 경로 기록, 같은 앱 여부 확인 또는 스토어 승인 판단을 하지 않습니다. 기존 각 초안 내부의 명시적 앱 이름 쌍 검사는 그대로 수행합니다. 파일은 읽기 전용이며 도구 자체가 결과 파일을 만들지 않습니다.

### 텍스트 파일 기반 수정 전·후 비교

수정 전후에 모두 파일 매핑을 사용하고 있다면 중간 JSON 초안을 생성하거나 저장하지 않고 두 설정 파일을 직접 비교할 수 있습니다.

```sh
python -B -m storecopy_doctor compare-files examples/files/before.json examples/files/config.json
python -B -m storecopy_doctor compare-files examples/files/before.json examples/files/config.json --output json
```

가상의 수정 전 예시에는 Google Play 이름 제한 초과, 명시적 이름 쌍 불일치, 한국어 Google Play 등록 항목 누락, 한국어 App Store 키워드 공백 등 발견 사항 4개가 있습니다. 이후 예시에서는 모두 해소되므로 이전 4개, 이후 0개, 사라짐 4개, 신규 0개, 유지 0개입니다. 언어 입력 유무 1개와 필드 측정 또는 상태 18개 중 5개가 달라지며 종료 코드 0입니다. 순서를 반대로 하면 종료 코드 1입니다.

두 설정은 모두 `file_schema_version: 1` 형식이어야 합니다. 기존 `check-files`의 파일 경로 및 용량 제한을 각 설정에 독립적으로 적용하며, 각 설정의 **실제 부모 폴더**를 기준으로 텍스트 파일을 읽습니다. 서로 다른 설정 폴더도 지원합니다. 각 설정 JSON은 4 MiB 이하, 참조 텍스트 합계도 각각 4 MiB 이하입니다. 파일명이나 매핑 순서는 비교 범위의 기준이 아니고, 읽은 초안의 스토어·언어·릴리스 유형·명시적 이름 쌍이 기존 비교 범위 규칙과 일치해야 합니다. 검사 중 변경되지 않는 로컬 두 버전을 사용하세요.

두 설정 및 모든 참조 파일을 성공적으로 읽고 검증해야 보고서가 출력됩니다. 나중에 읽는 파일에서 문제가 생겨도 이전/이후 구분과 검증한 필드 위치를 표시하되 원문과 파일 경로는 포함하지 않고, 종료 코드 2와 빈 표준 출력만 반환합니다. 비교 범위가 다르면 기존 범위 불일치 진단을 사용합니다. 인라인 초안이나 생성된 보고서를 파일 매핑으로 섞어 입력할 수 없습니다. 중간 파일을 만들지 않으며 같은 인라인 초안의 `compare`와 텍스트(기본값)/JSON 출력이 일치합니다. HTML 및 CSV 비교는 지원하지 않습니다. 실제 문구의 동일성이나 스토어 승인 여부를 판단하지 않습니다.

### 기존 발견 사항을 점진적으로 정리할 때 선택하는 로컬 게이트

기존 초안에 해결해야 할 발견 사항이 남아 있다면 `compare` 또는 `compare-files`의 명시적 `--fail-on new-or-worsened` 옵션으로 신규 발견 사항과 측정 가능한 제한 악화를 점검할 수 있습니다. 모든 기존 발견 사항을 한 번에 해결할 필요는 없지만, 최종 초안 및 실제 스토어 콘솔 검토를 대체하지는 않습니다.

```sh
python -B -m storecopy_doctor compare examples/gate/before.json examples/gate/improved.json --fail-on new-or-worsened
python -B -m storecopy_doctor compare examples/gate/before.json examples/gate/worsened.json --fail-on new-or-worsened --output json
python -B -m storecopy_doctor compare-files examples/files/before.json examples/files/before.json --fail-on new-or-worsened
```

세 가상 인라인 초안은 각각 이름 길이 초과와 자세한 설명 누락으로 발견 사항 2개가 있습니다. 개선 예시의 이름은 33→31 코드 포인트(30 제한 초과 거리 3→1)로 줄어 **게이트 종료 코드 0**이지만, 이후 상태는 여전히 `findings`이고 발견 사항 두 개를 그대로 표시합니다. 악화 예시의 이름은 33→34(초과 거리 3→4)로 늘어나 신규 발견 사항이 없어도 **게이트 종료 코드 1**입니다. 파일 매핑을 자기 자신과 비교하면 게이트는 0이지만 기존 발견 사항 4개가 남습니다. 옵션 생략 또는 명시적 `--fail-on after`에서는 세 비교 모두 기존 종료 코드 1 및 원래 보고서를 반환합니다.

선택 게이트의 작동 기준은 다음과 같습니다.

- 새로 발견된 식별자(기존 코드/스토어/언어/필드/비교 대상 언어 기준).
- 유지된 `OVER_LIMIT` 또는 `UNDER_LIMIT`가 해당 로컬 예산을 넘거나 미달하는 거리가 이전보다 엄격히 증가한 경우. 실제 예산 단위인 코드 포인트 또는 App Store 키워드의 UTF-8 바이트로 계산하며 참고용 계수나 진단 문구 파싱을 사용하지 않습니다. 거리가 같거나 줄어들면 이 조건은 작동하지 않습니다.
- 수치로 평가하지 않는 유지 발견 사항의 진단 세부 내용이 바뀌면 보수적으로 별도 검토 대상으로 처리합니다. 현재 비수치 발견 사항의 진단 문구는 고정되어 있으며, 게이트가 이런 발견 사항의 발생 횟수·심각도·문구 의미 또는 내용 변화를 측정하지는 않습니다. 변화 없는 진단도 개수와 전체 발견 사항을 그대로 보여 줍니다.

게이트가 작동하면 1, 작동하지 않으면 0, 입력 또는 비교 범위·출력 오류는 기존처럼 2입니다. 유효하지 않은 입력에는 부분 보고서를 내보내지 않습니다. 기존 이후 상태·필드 측정값·신규/사라짐/유지 발견 사항은 변경하지 않습니다. 선택형 JSON에만 별도 `gate` 객체로 기준, 종료 코드, 전체 이후/신규 개수, 유지된 수치 및 미평가 발견 사항의 개수, 작동한 발견 사항 수, 수치 악화 거리와 변경된 미평가 식별자를 추가합니다. 텍스트도 동일한 기준과 개수를 표시합니다. 기본 비교 출력은 기존 바이트 그대로이며, 단일 검사 명령 및 CI 래퍼의 단일 검사 모드에는 적용되지 않습니다.

**게이트 종료 코드 0은 발견 사항이 없거나 스토어 승인을 받았다는 뜻이 아닙니다.** 이 제한된 로컬 비교 기준에서 새 작동 항목이 없다는 의미입니다. 유지된 발견 사항은 여전히 검토해야 하며 계수나 진단 내용이 동일하다고 문구·품질·심각도가 동일하다는 뜻도 아닙니다. 실제 제출 전에는 기본 이후 초안 검사와 별도 공식 요구 사항을 확인하세요.

## CI 사전 검사 및 보고서 보관

발견 사항으로 CI 검사가 실패하더라도 보고서가 필요하다면 [소스 기반 래퍼](../examples/ci/preflight.py)를 사용하세요. 단일 검사 모드에서는 기존 `check` 또는 `check-files` 명령에 인수를 그대로 전달해 실행하고 종료 코드를 유지합니다. 신뢰할 수 있는 소스 체크아웃에서 현재 작업 폴더와 소스 외부의 임시 폴더를 지정합니다.

```sh
temp_root="$(mktemp -d)"
python -B examples/ci/preflight.py --mode inline --input examples/clean.json --runner-temp "$temp_root" --name clean --output json
python -B examples/ci/preflight.py --mode files --input examples/files/config.json --runner-temp "$temp_root" --name files --output html
```

예시는 각각 임시 폴더 아래 `clean/report.json`, `files/report.html`을 만듭니다. `examples/findings.json`을 `inline` 모드와 새로운 `--name findings`로 실행하면 발견 사항이 있어 종료 코드 1이지만 보고서를 보관합니다.

- 입력 위치는 실행한 폴더 기준 상대 경로나 명시적 절대 경로입니다. 기존 검사기의 입력 검증 규칙을 그대로 따릅니다. 원본 수정, 자동 탐색, 외부 조회나 배포는 하지 않습니다.
- 임시 폴더는 소스 및 실행 폴더와 분리된 기존의 절대 경로 일반 디렉터리여야 합니다. 새 하위 폴더 ID는 소문자 ASCII 영문으로 시작하며 영문·숫자·하이픈 1~48자, Windows 예약 이름은 금지합니다. 동일 이름의 폴더·파일·링크가 있으면 거부하고 동시 실행에서도 한 번만 새 폴더를 만들 수 있습니다. 수정 중인 적대적 디렉터리를 위한 보안 샌드박스는 아닙니다.
- 단일 검사 출력은 JSON(기본값), 텍스트, HTML 또는 CSV이고 파일명은 `report.json`, `report.txt`, `report.html`, `report.csv`로 고정됩니다. 기존 CLI 보고서 바이트와 동일하며 완전한 종료 코드 0/1 결과를 임시 파일에 저장한 뒤 원자적으로 공개합니다. 잘못된 입력(2)은 보고서를 만들지 않습니다. 래퍼 인수, 임시 폴더, 시간 초과 및 쓰기 실패도 종료 코드 2입니다. 이전 파일은 덮어쓰지 않습니다.
- 현재 Python과 체크아웃한 소스를 사용하고 의존성 설치, 임의 명령 평가, 별도 원격 브랜치 가져오기나 스토어 심사 수행을 하지 않습니다.

[GitHub Actions 예시](../examples/ci/storecopy-preflight.yml)는 고정 커밋의 checkout/setup-python/[upload-artifact v4.6.2](https://github.com/actions/upload-artifact/tree/ea165f8d65b6e75b540449e92b4886f43607fa02)를 사용합니다. 신뢰할 수 있는 `main` 푸시 또는 `main`에서 수동 실행하고, 저장소 권한은 읽기 전용이며 체크아웃 자격 증명을 보관하지 않습니다. 예시 파일을 신뢰하는 소스의 `.github/workflows/storecopy-preflight.yml`에 복사하여 모드와 입력을 자신의 허용된 초안으로 수정하세요. 다른 프로젝트에 소스를 포함했다면 래퍼 경로를 해당 신뢰된 소스로 지정하세요. 검증되지 않은 소스를 권한 있는 자격 증명으로 실행하지 마세요.

워크플로 검사 단계는 실제 종료 코드를 기록하고 동일한 코드로 종료합니다(`continue-on-error` 없음). 취소되지 않은 종료 코드 0 또는 1에서만 업로드 단계가 실행되어, 로컬 발견 사항 때문에 작업이 실패해도 보고서는 보관합니다. 종료 코드 2에서는 업로드하지 않습니다. 예시는 러너 임시 폴더의 고정 보고서 파일 하나만 7일간 저장하며 초안이나 프로젝트를 업로드하지 않습니다. 원문은 제외하지만 언어·필드·측정값 정보는 포함되므로 허가된 저장소/아티팩트 독자에게만 보관하세요. 아티팩트 업로드는 명시적으로 설정한 별도 GitHub Actions 동작이며, 스토어 제출이나 승인과 무관합니다.

단일 초안의 CSV 아티팩트를 보관하려면 래퍼에 `--output csv`를 지정하세요. 예시 워크플로를 수정할 경우 아티팩트 경로도 명시적으로 `report.csv`로 바꿔야 하며, 체크인된 기본 예시는 JSON을 유지합니다.

기존 전체 테스트는 실제 래퍼를 검사하고 POSIX Bash 환경에서는 예시 워크플로 셸 블록과 임시 러너 경로·아티팩트 보관 조건을 로컬에서 재현합니다. 로컬 테스트를 실제 호스팅 업로드 실행으로 간주하지 않습니다.

### CI 수정 전·후 비교 보고서 보관

같은 래퍼에서 두 개의 입력을 명시해 비교할 수 있습니다. 인라인 초안은 `--mode compare`, 파일 매핑은 `--mode compare-files`를 사용하고 `--input` 대신 **`--before`와 `--after` 모두** 지정합니다. 경로는 호출한 작업 폴더 기준 상대 경로나 절대 경로이며, 각 파일 매핑은 해당 설정의 실제 부모 폴더에서 파일을 읽습니다. 기존 로컬 비교 범위 제약도 동일합니다.

```sh
temp_root="$(mktemp -d)"
python -B examples/ci/preflight.py --mode compare --before examples/gate/before.json --after examples/gate/improved.json --fail-on new-or-worsened --runner-temp "$temp_root" --name comparison --output json
python -B examples/ci/preflight.py --mode compare-files --before examples/files/before.json --after examples/files/before.json --fail-on new-or-worsened --runner-temp "$temp_root" --name file-comparison --output text
```

예시는 각각 `comparison/report.json` 및 `file-comparison/report.txt`를 보관합니다. 두 경우 모두 선택 게이트 종료 코드 0이지만 이후 발견 사항은 각각 2개 및 4개 남아 있습니다. 첫 예시의 이후 경로를 `examples/gate/worsened.json`으로 변경하면 동일한 발견 사항 식별자가 유지되더라도 수치 제한 악화로 게이트는 1입니다. 종료 코드 0/1 모두 전체 이후 발견 사항 및 게이트 근거와 개수를 포함한 기존 비교 보고서를 보관합니다. 게이트 0은 발견 사항 해결, 문구 동일성 또는 스토어 승인 확인을 의미하지 않습니다.

비교 기본값은 `after`입니다. `--fail-on`을 생략하거나 `--fail-on after`를 지정하면 기존 비교 보고서 및 이후 상태 종료 코드를 유지합니다. `--fail-on new-or-worsened`는 명시적으로 선택한 비교 모드에서만 가능합니다. 비교 출력은 JSON(기본값)이나 텍스트이며 HTML과 CSV는 지원하지 않습니다. 단일 검사 및 비교 인수를 섞어 사용할 수 없습니다. 기존 CLI에 경로와 옵션을 인수 그대로 전달하며 파일 내용 평가나 원격 브랜치 지정은 하지 않습니다. 두 입력 검증이 모두 성공해야 보고서를 보관하며, 오류 2에서는 새 보고서를 만들지 않습니다. 이전과 동일한 임시 폴더의 새 ID 생성·원자적 보고서 저장·덮어쓰기 방지 규칙을 적용합니다.

별도의 [GitHub Actions 비교 예시](../examples/ci/storecopy-compare-preflight.yml)는 단일 검사 예시와 같은 고정 액션 커밋 및 신뢰할 수 있는 main/읽기 전용 조건을 사용합니다. 신뢰하는 소스의 `.github/workflows/storecopy-compare-preflight.yml`로 복사하고 단계 환경의 모드·두 입력 경로·게이트 기준을 자신의 허용된 스냅샷으로 지정하세요. 기본 예시에서는 가상의 개선 초안과 `new-or-worsened`를 사용하고 실제 숫자 종료 코드를 `GITHUB_OUTPUT`에 기록한 후 같은 코드로 종료합니다. 별도 아티팩트 단계는 0/1에서만 고정 JSON 보고서를 보관하며, 이후 발견 사항이 남아 있는 게이트 0도 포함합니다. 코드 2 또는 취소 시 업로드하지 않고 이전 파일을 새 보고서로 간주하지 않습니다. 기존 단일 검사 워크플로는 변경되지 않습니다.

기존 테스트는 두 입력 방식의 실제 비교 워크플로 셸 블록 및 보관 조건을 로컬에서 재현합니다. 실제 호스팅 업로드나 스토어 작업이 수행됐다는 의미는 아닙니다. 제출 전 기본 이후 초안 검사와 실제 콘솔을 별도로 검토하세요.

## 입력 구조

입력은 UTF-8 JSON 파일 하나입니다. `schema_version`은 정수 1이고 `stores`에는 `google_play`, `app_store` 중 하나 또는 둘 모두를 사용할 수 있습니다.

- `required_locales`: 내가 준비해야 할 언어 목록입니다. 스토어가 모든 앱에 요구하는 언어 목록이라는 뜻은 아닙니다.
- `listings`: 각 언어별 문구입니다. 누락된 필수 언어는 발견 사항으로 표시되며, 목록 밖에 추가로 넣은 언어도 검사합니다.
- `name_pairs`: 서로 이름이 **완전히 같아야 한다고 직접 정한** 언어 쌍입니다. `{"google_play":"ko-KR","app_store":"ko"}`처럼 적습니다. 두 스토어가 모두 설정되어 있고 각 언어가 해당 `required_locales`에 있어야 합니다. 원문이 비어 있으면 별도 이름 비교는 생략됩니다. 시장별로 이름이 다른 경우에는 쌍을 선언하지 마세요.
- App Store의 `release_type`: 명시적으로 `update`일 때만 `whats_new`가 로컬 필수 필드가 됩니다. `initial` 또는 생략 시에는 필수로 판단하지 않습니다.

Google Play는 한국어 `ko-KR`, 일본어 `ja-JP`를 사용하고 App Store Connect는 `ko`, `ja`를 사용합니다. 언어 표기법만 확인하며, 해당 스토어가 모든 표기를 지원한다고 판정하거나 자동으로 변환하지 않습니다. 영문 README의 [JSON 예시](../README.md#your-local-input)와 [입력 상세 규격](PROFILE.md)을 참고하세요.

## 로컬 길이 예산

2026-12-29 KST에 공식 문서의 숫자를 확인했습니다. 문자 수를 제한하는 공식 문서에서 정확한 유니코드 계수 단위까지 명시하지 않았으므로, 문자 제한은 코드 포인트 기준의 **로컬 예산**으로 적용하며 모든 문자열에 UTF-16 단위와 UTF-8 바이트도 표시합니다.

| 스토어 | 입력 필드 | 로컬 제한 | 로컬 필수 여부 |
| --- | --- | ---: | --- |
| Google Play | 앱 이름 `app_name` | 30 코드 포인트 | 필수 |
| Google Play | 짧은 설명 `short_description` | 80 코드 포인트 | 필수 |
| Google Play | 자세한 설명 `full_description` | 4,000 코드 포인트 | 필수 |
| App Store | 앱 이름 `app_name` | 2–30 코드 포인트 | 필수 |
| App Store | 부제 `subtitle` | 30 코드 포인트 | 선택 |
| App Store | 설명 `description` | 4,000 코드 포인트 | 필수 |
| App Store | 키워드 `keywords` | 100 UTF-8 바이트 | 필수 |
| App Store | 홍보 문구 `promotional_text` | 170 코드 포인트 | 선택 |
| App Store | 새 버전 설명 `whats_new` | 4,000 코드 포인트 | 명시적 업데이트만 필수 |

Apple의 [App Store Connect 속성 설명](https://developer.apple.com/help/app-store-connect/reference/app-information/platform-version-information/)은 키워드에 100바이트를 명시하지만, [제품 페이지 안내](https://developer.apple.com/app-store/product-page/)는 100문자로 표현합니다. 이 도구는 보수적으로 UTF-8 100바이트를 사용합니다. 실제 콘솔의 계수나 승인 여부와 같다는 보장은 없습니다.

예를 들어 한글 완성형 `가`는 코드 포인트 1개, UTF-16 단위 1개, UTF-8 3바이트입니다. 분해형 `가`는 각각 2개, 2개, 6바이트입니다. 겉보기에는 같아도 원문이 다르므로 도구는 임의로 정규화하거나 자르지 않습니다. 여러 문자로 구성된 이모지도 하나의 보이는 글자 단위로 셈하지 않습니다.

## 결과와 다음 단계

- **0:** 이 로컬 프로필의 발견 사항 없음. 스토어 승인 완료라는 뜻이 아닙니다.
- **1:** 누락, 공백 필수 필드, 길이 초과, 이름 불일치 또는 입력 위생 관련 발견 사항이 있습니다.
- **2:** 잘못된 입력 파일·인수 또는 출력 오류입니다. 검증되지 않은 입력으로 부분 결과를 만들지 않습니다.

결과에는 문구 본문이나 원본 경로를 넣지 않습니다. 언어와 필드명, 측정값 및 발견 사항으로 수정할 위치를 찾을 수 있습니다. 명시한 단일 일반 파일만 읽고 하위 폴더를 탐색하지 않습니다. 4 MiB 이내의 BOM 없는 UTF-8 JSON을 사용하세요.

[검사 규칙과 공식 출처](PROFILE.md)에는 지원 필드, 발견 사항 코드, 출처 확인일 및 한계가 있습니다. 실제 제출 전에는 앱에서 제공하는 기능과 문구가 맞는지, 유료 기능이나 구독이 명확하게 표시되어 있는지, 저작권·상표권과 스토어 정책, 현재 콘솔의 필수 항목 및 계정·테스트·심사 조건을 별도로 검토하세요.
