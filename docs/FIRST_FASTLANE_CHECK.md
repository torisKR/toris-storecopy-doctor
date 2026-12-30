# First Fastlane metadata check / Fastlane 문구 첫 검사

[README](../README.md) · [한국어 README](README.ko.md) · [Local profile](PROFILE.md)

Already have `fastlane/metadata` in an app or game? Use the maps and checks you
already have, without installing Fastlane or signing in. This walkthrough
runs a **fictional** Korean game outside the tool's checkout: build the
portable Python archive, make a clean check, detect two intentional
regressions, then restore the clean result.

이미 앱·게임에 Fastlane 문구 파일이 있다면 아래 합성 실습부터 실행하세요.
도구 저장소 밖에서 단일 Python 파일로 깨끗한 검사 → 의도한 문제 2개 발견
→ 원복까지 확인합니다. 실제 스토어 업로드, 심사·정책 판정이 아닙니다.

## 1. Get the tool and make a disposable practice folder / 실습 준비

Requirements: Git, Python 3.9+, a trusted local filesystem supporting
hardlinks. These commands work with Python in a normal shell or PowerShell;
if your interpreter command is `python3` or `py -3`, use it instead of
the outer `python` commands. Run one line at a time, not as a single
stop-on-error batch (the demo intentionally returns exit 1 later).
Choose a directory where these two new folder names do not yet exist.

Git과 Python 3.9 이상, 일반 하드링크를 지원하는 로컬 디스크가 필요합니다.
아래 명령은 직접 한 줄씩 실행하세요. 두 폴더 모두 새 이름이어야 합니다.
후속 실습의 종료 코드 1은 의도된 결과입니다.

```sh
git clone https://github.com/torisKR/toris-storecopy-doctor.git
cd toris-storecopy-doctor
```

Review the trusted source before building/executing it. The archive is a
local build from your chosen checkout, not a downloaded or signed release.
The builder refuses to overwrite an existing archive.

<!-- tested: setup -->
```sh
python -B -c "from pathlib import Path; import shutil; root=Path('../storecopy-first-use'); root.mkdir(); shutil.copytree('examples/fastlane', root/'before'/'fastlane'); shutil.copytree('examples/fastlane', root/'after'/'fastlane'); shutil.copytree('examples/shared-apple', root/'shared-apple')"
python -B scripts/build_zipapp.py --output ../storecopy-first-use/storecopy-doctor.pyz
```

```sh
cd ../storecopy-first-use
```

<!-- tested: version -->
```sh
python -B storecopy-doctor.pyz --version
```

The working directory is now a separate practice project, not the tool
repository. The two copies each contain the same fictional
[Fastlane plan config](../examples/fastlane/config.json) and text files.
Only the tool archive is needed at runtime; the source checkout need
not be alongside the practice project. The separate shared-Apple text
example was also copied for the optional recipe below.

## 2. Save a clean before map / 변경 전 기준본

**Keep both text trees. A file map is only a set of relative path references,
not a snapshot of their contents.** Do not edit the `before` tree while
working on or comparing your `after` tree.

파일 매핑은 원문 사본이 아니라 상대 경로 목록입니다. 예시처럼
`before/fastlane`과 `after/fastlane`에 실제 텍스트 파일을 따로 보관하고
변경 전 기준본은 수정하지 마세요.

The following helper command uses the existing `plan-fastlane` CLI, waits
for a successful plan, and saves its stdout bytes unchanged into an explicit
**new** filename via exclusive creation. It avoids relying on shell-specific
redirection encoding. Keep the generated map beside its plan config; their
relative paths use that physical directory. If saving fails, stop and check
the local output file; use another new filename rather than overwriting it.

<!-- tested: before -->
```sh
python -B -c "from pathlib import Path; import subprocess,sys; archive,config,output=sys.argv[1:]; data=subprocess.check_output([sys.executable,'-B',archive,'plan-fastlane',config]); f=Path(output).open('xb'); f.write(data); f.close()" storecopy-doctor.pyz before/fastlane/config.json before/fastlane/local-map.json
python -B storecopy-doctor.pyz check-files before/fastlane/local-map.json --output json
```

Expected exit **0**, 2 supplied listings, 9 measured fields, 0 findings.
Planning only finds selected file references; `check-files` reads the copy
and reports the actual local findings. The map helper writes a separate map
file; the check itself only writes to stdout.

## 3. Introduce two deliberate local overflows / 일부러 예산 2개 초과

Only the private, disposable `after` copy below is edited. Never run this
synthetic modification command against real app metadata.

<!-- tested: edit -->
```sh
python -B -c "from pathlib import Path; p=Path('after/fastlane/metadata'); (p/'android/ko-KR/short_description.txt').write_bytes((chr(0xac00)*81).encode('utf-8')); (p/'ko/keywords.txt').write_bytes((chr(0xac00)*34).encode('utf-8'))"
```

<!-- tested: after -->
```sh
python -B -c "from pathlib import Path; import subprocess,sys; archive,config,output=sys.argv[1:]; data=subprocess.check_output([sys.executable,'-B',archive,'plan-fastlane',config]); f=Path(output).open('xb'); f.write(data); f.close()" storecopy-doctor.pyz after/fastlane/config.json after/fastlane/local-map.json
python -B storecopy-doctor.pyz check-files after/fastlane/local-map.json
```

The plan exits **0**, but the check intentionally exits **1**. Its relevant
output (excerpt from the actual synthetic run):

```text
  [OVER_LIMIT] app_store / ko / keywords: Local utf8_bytes count 102 exceeds maximum 100.
  [OVER_LIMIT] google_play / ko-KR / short_description: Local code_points count 81 exceeds maximum 80.
```

Google Play's short-description limit is 80 characters according to its
[listing setup guide](https://support.google.com/googleplay/android-developer/answer/9859152?hl=en).
The local profile measures it in code points. Apple gives different
keyword units in its [field reference](https://developer.apple.com/help/app-store-connect/reference/app-information/platform-version-information/)
(100 bytes) and [product-page guide](https://developer.apple.com/app-store/product-page/)
(100 characters). The tool uses a conservative local UTF-8 byte budget,
not a claim about the real console's encoding or acceptance behavior.
See [the profile](PROFILE.md) for the other counts and limits.

한글 `가` 34개는 34 코드 포인트지만 UTF-8에서 102바이트입니다. 따라서
Apple 키워드 로컬 예산 100바이트를 초과합니다. Play 짧은 설명은 로컬
코드 포인트 81개로 예산 80개를 초과합니다. 둘 다 실제 스토어가 어떻게
검사할지 보장하지 않는 로컬 규칙입니다.

## 4. Compare the two snapshots and fix the new findings / 회귀 검토

<!-- tested: gate -->
```sh
python -B storecopy-doctor.pyz compare-files before/fastlane/local-map.json after/fastlane/local-map.json --fail-on new-or-worsened --output json
```

Expected exit **1**: before findings 0, after findings 2, new findings 2,
triggering findings 2. The output omits copy and input paths. **Do not
compare two differently named maps pointing to the same edited text
tree:** a map written before an edit still reads the edited text later.
Both maps could report the same two findings as retained and give a
new-or-worsened gate exit 0. It means no new triggers in those loaded
inputs, **not** that the draft was clean or the old text was preserved.

예상 종료 코드 1, 변경 전 0건/변경 후 2건/신규 2건입니다. 같은 원문을
가리키는 매핑 두 개를 비교하면 변경 전 파일을 보존하지 못합니다.
게이트 0이라도 기존 발견 사항이 남을 수 있으므로 결과 내용을 확인하세요.

Restore the two fictional text files from the unchanged before tree.
No new map is needed because the paths and declared scope are unchanged.

<!-- tested: restore -->
```sh
python -B -c "import shutil; from pathlib import Path; source=Path('before/fastlane/metadata'); target=Path('after/fastlane/metadata'); shutil.copyfile(source/'android/ko-KR/short_description.txt', target/'android/ko-KR/short_description.txt'); shutil.copyfile(source/'ko/keywords.txt', target/'ko/keywords.txt')"
python -B storecopy-doctor.pyz check-files after/fastlane/local-map.json --output json
python -B storecopy-doctor.pyz compare-files before/fastlane/local-map.json after/fastlane/local-map.json --fail-on new-or-worsened --output json
```

Both now exit **0**, with zero local after findings. A passing measure does
not establish content equality, app quality, policy compliance or submission
readiness. Exit **2** means invalid/incompatible input or I/O failure: stop
and review the diagnostic, not a missing translation or a clean gate.

## 5. Use your app's existing metadata / 실제 앱에 적용

- Build the archive from your reviewed source. Copy only the archive to a
  chosen local tools folder, or address its absolute path with quotes
  when it contains spaces. Do not copy credentials or private source
  content into the tool repository.
- Place a new, explicit plan config such as
  [the sample](../examples/fastlane/config.json) in your own project's
  `fastlane` directory (or a chosen common parent). Set the metadata
  roots relative to that file and list the literal required locale
  folder names. Play Korean is commonly `ko-KR`, Apple Korean `ko`;
  the planner does not infer aliases or store eligibility. Select the
  actual Apple initial/update type and use explicit name pairs only if
  the names should be identical. For a single-store project, omit the
  other store and cross-store pairs.
- Use the same map helper from step 2 with your archive, plan and new
  map paths. Keep the map beside its config. A standard map/check
  requires no source checkout or network; file paths inside the config
  must meet [the portable reference rules](../README.md#check-existing-text-files).
  Outer directory paths may contain spaces if quoted.
- For comparisons keep *separate actual file trees* and generate a
  fresh map in each when files/locale declarations change. Both
  snapshots must have matching declared comparison scope. Check each
  draft directly when changing the scope. Review remaining findings
  even after a nontriggering gate. Never upload this synthetic example.

실제 프로젝트는 필요한 스토어 및 언어만 명시하고 각 메타데이터 루트는
설정 파일 위치 기준 상대 경로로 지정합니다. 변경 전/후 실제 텍스트
스냅샷과 매핑을 각각 보관하세요. 파일이 바뀌면 새 매핑을 해당 스냅샷
폴더에 만들고, 단순 검사와 게이트 결과를 구분하세요.

The planner reads only supported metadata file references, not Fastlane
configuration, fallback semantics, images, credentials, or the store.
See upstream [Supply metadata](https://docs.fastlane.tools/actions/supply/)
and [Deliver localized metadata](https://docs.fastlane.tools/actions/deliver/#localized-metadata),
then the [full planner contract](../README.md#plan-a-file-map-from-existing-fastlane-metadata).
All examples and reports are local and synthetic; no actual submission or
third-party outreach is involved.

## Shared App Store text

[Fastlane Deliver](https://docs.fastlane.tools/actions/deliver/#default-values)
supports a special `metadata/default` folder. The StoreCopy plan deliberately
does not resolve that fallback. Instead, when you have **reviewed and
chosen** the same source text for multiple actual locale labels, use an
[explicit file map](../examples/shared-apple/config.json). This fictional
update selects shared name, keywords and release notes from three files,
and gives `en-US` and `ko` their own descriptions. Do not declare
`default` as a locale. Each relative path is anchored beside the map:
no copy of the shared text into every language folder is necessary.

Fastlane의 `metadata/default`는 실제 언어 폴더가 아닙니다. 각 언어에서
공유할 문구를 직접 확인한 경우, 예시 매핑처럼 `en-US`와 `ko`가 같은
이름·키워드·변경 내역 파일을 가리키게 하고 설명만 각 언어로 지정하세요.
StoreCopy는 실제 Fastlane 설정 병합, 원격 App Store Connect 언어 목록,
기본 언어 표시 방식 또는 번역 품질을 판단하지 않습니다.

Step 1 copied this example into the practice project's `shared-apple`
folder, so you can run these from `storecopy-first-use` without the source:

<!-- tested: sharedarchive -->
```sh
python -B storecopy-doctor.pyz check-files shared-apple/config.json --output json
python -B storecopy-doctor.pyz plan-handoff shared-apple/config.json --mode files --output json
```

Alternatively, from the original source checkout:

<!-- tested: sharedsource -->
```sh
python -B -m storecopy_doctor check-files examples/shared-apple/config.json --output json
python -B -m storecopy_doctor plan-handoff examples/shared-apple/config.json --mode files --output json
```

Both checks exit **0**, with 2 supplied listings, 8 measured fields,
0 findings and 0 handoff tasks. This verifies only the explicitly selected
local text; a shared reference does not establish an up-to-date translation,
effective Fastlane inheritance or store acceptance. No account access or
remote query is made.

두 명령 모두 종료 코드 **0**입니다. 등록 항목 2개, 측정 필드 8개,
로컬 발견 사항 0개, 번역 인계 작업 0개입니다. 실제 공유 원문과 언어별
선택이 적절한지 별도로 검토하세요. 실제 배포나 심사 판정이 아닙니다.
