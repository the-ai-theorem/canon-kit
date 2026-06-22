# Canon 자동 숙지 · 저-context 로딩 — 구현 계획

> 상태: **설계 확정, 구현 대기** · 작성 2026-06-21 · 재개 예정 2026-06-22
> 결정: 전송 방식 = **하이브리드** / 이 문서는 구현 재개용 단일 참조점.

---

## 0. 요구사항 (원본)

1. 프로젝트 실행 시 그 프로젝트의 agent가 **자동으로 canon을 숙지**하고 있어야 함.
2. 1)을 위해 **많은 context를 쓰지 않고** 전체 개요만 숙지, 필요 시 참조 → token/context 사용에
   영향 최소화.

canon-kit 모델: canon을 글로벌 설치 후 각 프로젝트가 레퍼런스로 활용.

---

## 1. 현재 구조 진단

### 동작
- 글로벌 스토어 `~/.theorem/canon/<repo>/<version>/core/`:
  `raw/<doc>.md` + `index.json`({path,title,description,bytes}) + `core.compact.md`(전체 평탄화).
- 프로젝트 `.theorem/`: `manifest.json`(`core_path` = 글로벌 스토어 **절대경로**)만 저장.
  **heavy 콘텐츠는 복사/심링크하지 않음** — 설계 의도 (`packages/project.py:3`, `packages/installer.py:11`).
- `tait init --services ...`이 벤더 룰파일을 생성:
  - Claude → `AGENTS.md`, Cursor → `.cursor/rules/canon.mdc`(`alwaysApply:true`),
    Gemini → `GEMINI.md`, Copilot → `.github/copilot-instructions.md` (`packages/providers.py:129`).
  - 룰파일이 "`.theorem/core/`를 먼저 로드하라"고 지시.

### 핵심 결함 (codex gpt-5.4 교차검증 완료)

| # | 문제 | 코드 근거 | codex 판정 |
|---|------|----------|-----------|
| 1 | 룰은 `.theorem/core/...`(프로젝트 상대경로)를 읽으라 하지만 install이 프로젝트에 `core/`를 만들지 않음 → "file not found". 요구사항 1이 사실상 깨짐 | `agents.py:147,226` vs `installer.py:33` | 방향 맞음(경로 결함 확인) |
| 2 | 룰이 "Full context: `core.compact.md`"(canon 전체)를 **먼저** 로드하라고 안내 → 수천 토큰. 요구사항 2 위배 | `agents.py:147,226` | **확인** |
| 3 | manifest가 절대경로(`core_path`,`global_home`) 저장 → 머신 종속, 팀 공유·CI 불가 | `installer.py:56` | 대체로 확인 |
| 4 | init마다 엔진 프롬프트에 canon 전체 주입 → 매번 비용 큼 | `agents.py:179,190,193` | **확인** |

> codex 정정: 이 레포는 Claude용으로 `CLAUDE.md`가 아니라 **`AGENTS.md`**를 씀. 설계는
> 벤더별 outfile / `alwaysApply:true`를 그대로 유지해야 함.

---

## 2. 확정 설계 — 3-Tier 컨텍스트 모델

- **Tier 0 (항상 로드, ≤600토큰)** — 벤더 룰파일에 **결정론적으로 임베드**.
  - 바인딩 룰 요약: 외부근거 R1–R4, 약어 1회 확장, 이모지 금지, 언어정책, commit-msg, memory recall.
  - **MAP**: `index.json`을 `제목 — 한 줄 설명 — 경로` 표로 렌더 → 요구사항 2의 "전체 개요".
  - 커밋되고 벤더가 자동 로드 → **요구사항 1 충족, 추가 액션 0**.
- **Tier 1 (필요 시)** — MAP을 보고 해당 `raw/<doc>.md` 1개만 열기 (수백~수천 토큰, 관련 시만).
- **Tier 2 (최후)** — `core.compact.md` 전체. 정말 전부 필요할 때만.

### 전송 방식 = 하이브리드 (확정)
가벼운 것만 프로젝트로, 무거운 것은 글로벌 + CLI.
- 프로젝트로 커밋: Tier 0 digest(룰파일 임베드) + `index.json` 미러(라우팅 테이블).
- 글로벌에만 유지: `raw/`, `core.compact.md`.
- 접근: 평상시 네이티브 Read(미러된 가벼운 것) → heavy는 `tait show <doc>` / `tait show --all`(**폴백·CI 전용**).
- 근거: "복사 안 함/Windows" 설계 의도 유지 + 절대경로/심링크 0 + 평상시 토큰 영향 0.
- 폐기된 대안: 프로젝트 `core/` materialize(심링크+복사) — 설계 의도 충돌·staleness·cleanup 복잡(codex 위험 지적).

### 산출물 레이아웃 (목표)
```
~/.theorem/canon/<repo>/<ver>/core/
  raw/<doc>.md            # Tier 1 (글로벌만)
  core.compact.md         # Tier 2 (글로벌만)
  index.json              # 메타
  digest.md   ← 신규      # Tier 0 본문 (build_core 시점 결정론 생성)
  digest.json ← 신규      # Tier 0 기계판(MAP 데이터)

<project>/.theorem/
  manifest.json           # repo_id + version (절대 core_path 제거)
  index.json   ← 커밋     # 라우팅 테이블 미러
  config.json, memory/

<project>/ 루트 (벤더 자동 로드, 커밋)
  AGENTS.md / .cursor/rules/canon.mdc / GEMINI.md / .github/copilot-instructions.md
    └─ Tier 0 digest 임베드 (≤600토큰)
```

---

## 3. 구현 작업 (파일별, 우선순위 순)

### P1 — `packages/agents.py` (로딩 역전 + 비용 절감)
- [ ] `build_prompt()`: 엔진 프롬프트에서 **canon 전체(`core.compact.md`) 주입 제거**, `digest.md`만 전달 (문제 4).
- [ ] 룰 본문/`fallback_text()`: 로딩 순서 **역전** — Tier 0 항상 → Tier 1 선택 → Tier 2 최후 (문제 2).
- [ ] `.theorem/core/` 부재 시 "`tait update` 실행" 안내 문구 추가 (문제 1 가드).
- [ ] 벤더별 outfile / `alwaysApply:true` 유지 (CLAUDE.md로 바꾸지 말 것).
- [ ] Tier 0 digest는 새로 만들 게 아니라 P2의 `digest.md`를 임베드만.

### P2 — `packages/source.py` `build_core()` (결정론적 digest 생성)
- [ ] `digest.md` + `digest.json` 생성: 바인딩 룰 고정 텍스트 + `index.json` 기반 MAP.
- [ ] canon 문서 ≥15개면 MAP을 디렉터리별(theorem-config / glossary / knowledge / templates / domains) 그룹화.
- [ ] Tier 0 **토큰 상한(≤600) 강제** 로직(초과 시 그룹 헤더만).
- [ ] codex 권고: 빌드 시 1회 생성(= install/update). init은 재계산 금지.

### P3 — `packages/installer.py` (manifest 상대화 + 미러)
- [ ] manifest에 절대 `core_path` 대신 `repo_id`+`version` 저장 (문제 3). 호환 위해 `core_path`는
      파생값으로만(또는 read 시 재계산). `MANIFEST_SCHEMA` v2→v3 검토.
- [ ] install/update 시 프로젝트 `.theorem/`로 `index.json`(+필요 시 digest) 미러.

### P4 — `packages/cli.py` (`tait show`)
- [ ] `tait show <doc>` / `tait show --all` 서브커맨드: manifest → 글로벌 스토어 resolve 후 출력.
- [ ] **폴백·CI 전용** 위치 부여(평상시 주 경로는 네이티브 Read).
- [ ] `_core_dir()`가 manifest 상대화(P3)와 정합되게 수정.

### P5 — 테스트 (`test/`)
- [ ] Tier 0 토큰 상한 회귀.
- [ ] digest 결정론성(동일 canon → 동일 digest).
- [ ] `tait show` resolve(스토어 있음/없음).
- [ ] 경로 결함 회귀: 생성된 룰이 가리키는 경로가 실제로 읽힘.
- [ ] manifest 상대화 round-trip(install→update→relink).

---

## 4. codex 교차검증 요약 (gpt-5.4, read-only, 레포 직접 확인)

- 확인: 문제 2·4, digest 결정론 생성이 최고 가치.
- 반박/조정: 원안 "프로젝트 core/ 복사·심링크"는 설계 의도 충돌 → 하이브리드로 회피.
- 추가 채택: build 시 digest 생성, manifest 상대화.
- 정정: Claude = AGENTS.md.
- 재실행 방법: 레포 루트에서
  `codex exec --skip-git-repo-check -m gpt-5.4 -c sandbox_mode=read-only "<prompt>"`
  (ChatGPT 계정은 `gpt-5.4`만 사용 가능; gpt-5.x-codex 계열은 400 not supported).

## 5. 열린 항목 / 결정 필요
- [ ] `index.json` / digest를 프로젝트에 **커밋**할지 vs gitignore할지 — `.theorem/` 추적 정책 확정 필요
      (codex 지적: 현재 코드에 정책 미정의). 기본안: Tier 0(룰파일)·`index.json` 커밋, heavy는 미추적.
- [ ] `MANIFEST_SCHEMA` 버전 범프 시 기존 프로젝트 마이그레이션 경로.
- [ ] Tier 0 토큰 상한 600의 적정성(실제 canon 빌드 후 측정 필요 — 현재 canon 서브모듈 미체크아웃).
