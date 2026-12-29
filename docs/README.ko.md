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
