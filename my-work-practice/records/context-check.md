# 안내판 불러오기 확인 기록 (2026-12-01)

Claude Code 2.1.333에서 `/context`의 Memory files 항목으로 안내판(`CLAUDE.md`)이 실제 입력에 들어갔는지 확인했다. 개인 경로는 `<home>`·`<workspace>`로 바꿔 적었다.

## 1. 대화형 화면 (사용자가 직접 실행)

원본 폴더에서 `claude`를 실행하고 첫 요청 전에 `/context all`을 입력했다.

| 종류 | 경로 |
|---|---|
| User | `<home>\.claude\CLAUDE.md` (개인 전역 지시) |
| Project | `<workspace>\my-work-practice\CLAUDE.md` (안내판) |
| AutoMem | `<home>\.claude\projects\...\memory\MEMORY.md` (자동 메모리) |

→ 대화형 기본 환경에서는 안내판이 불러와진다.

## 2. 1차 자동 시험 조건 (`--restricted` 포함) — 무효 처리

`--setting-sources project --restricted ...` 옵션으로 `/context`를 실행하자 **Memory files 항목 자체가 없었다**. `--restricted`만 단독으로 줘도 같았다. `claude --help`의 설명은 이 옵션이 "user, project and local settings files"를 무시한다고 적고 있다.

→ 1차 시험의 원본도 안내판이 입력에 없었다. 실제로 1차 원본 기록의 요청 1·2·4는 `CLAUDE.md`를 Read 도구로 직접 열었다. 그래서 1차 기록은 안내판 유무 비교로 쓸 수 없어 `v1-restricted-invalid/`에 보관만 한다.

## 3. 2차 자동 시험 조건 (최종)

`--restricted`를 빼고 나머지는 [environment.json](environment.json)과 같은 옵션으로 `/context`를 실행했다(`/context` 확인 때만 `--disable-slash-commands` 제외).

| 폴더 | Memory files |
|---|---|
| 원본 `my-work-practice` | `<home>\.claude\CLAUDE.md` + `<workspace>\my-work-practice\CLAUDE.md` |
| 복사본 `my-work-practice-no-guide` | `<home>\.claude\CLAUDE.md` 만 |

→ 두 조건의 차이는 안내판뿐이다. 자동 메모리는 `autoMemoryEnabled:false`로 빠졌다. 개인 전역 지시는 양쪽에 똑같이 남아 교안 안내대로 그대로 두고 한계로 적는다.
