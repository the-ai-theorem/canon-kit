# Canon/Domain 저장소 재설계 — 중복 제거 · 재현성 · 커스텀 콘텐츠

> 상태: **P0 구현 완료, P1~P4 대기** · 작성 2026-06-23 · codex(gpt-5.5) 4라운드 교차검증 완료
> 이 문서는 구현 재개용 단일 참조점. 관련: [`canon-context-loading-plan.md`](canon-context-loading-plan.md)

---

## 0. 요구사항 (원본)

1. canon-kit으로 설치 후 `tait update`로 **항상 최선의 canon**으로 갈 수 있어야 함.
2. 글로벌 다중버전 캐시로 프로젝트별 버전 분기는 해결됨 → 남은 **버전 내·버전 간 데이터 중복** 제거.
   단, **높은 정확성 + context 최적화 + 처리속도 극대화**가 전제.
3. node `package.json`처럼 **git엔 메타정보만** 저장, 프로젝트 `init` 시 실제 도메인 문서를 **fetch**.
4. **사용자 커스텀 콘텐츠를 GitHub로 관리**할 수 있어야 함. 도메인의 핵심은 canon 참조.
5. 프로젝트별로 canon 버전·도메인 버전이 다를 수 있음.

---

## 1. 현재 구조 진단

### 동작
- 글로벌 캐시 `~/.theorem/canon/<repo-id>/<version>/`:
  - `tree/` — 레포 원본 전체(verbatim)
  - `core/raw/<doc>.md` + `core/index.json`(`{path,title,description,bytes}`) + `core/core.compact.md`(전체 평탄화)
- 프로젝트 `.theorem/manifest.json`만 저장(`core_path` = 글로벌 **절대경로**). heavy 콘텐츠 미복사
  (`packages/project.py:6`, `installer.py:11`).
- 도메인: `tait domain add`가 글로벌 `tree/`에서 `domain/<name>` 하위를 **프로젝트로 복사**
  (`domains.py` `_copy_into_project` → `.theorem/domains/<name>`).
- `tait update`(무인자)는 manifest의 `canon_ref`를 **그대로** 재설치(`installer.py:179`).
  최신 이동은 `tait update --latest`만(`cli.py:347`).

### 실측 중복 (설치된 1버전 = 1.3MB)

| 경로 | 크기 | 정체 |
|---|---|---|
| `tree/` | 752K | 레포 전체. 도메인 추출에만 사용 |
| `core/raw/` | 332K | tree의 md를 **재복사** |
| `core/core.compact.md` | 259K | 그 md를 **다시 이어붙인 사본** |

→ 마크다운이 **버전 내 3중 저장** × 버전 간 ~90% 동일 중복.

### 핵심 결함 (codex 교차검증 완료)

| # | 문제 | 코드 근거 | codex 판정 |
|---|------|----------|-----------|
| 1 | `tait update`(무인자)가 핀된 ref 재설치만 → 최신 보장 안 됨 | `installer.py:179` | 확인 |
| 2 | 캐시 키가 **sanitized ref(움직이는 태그)**, 불변 commit 아님 → 태그 이동 시 재설치가 어긋남(멱등성 깨짐) | `source.py:59` `installer.py:99` | **확인(핵심)** |
| 3 | 버전 내 3중 + 버전 간 중복 | `source.py build_core/build_compact` | 확인 |
| 4 | manifest가 절대경로(`core_path`) 저장 → 머신 종속, 팀 공유·CI 불가 | `installer.py:56` | 확인 |
| 5 | `tree/`는 `domain add`뿐 아니라 `domain list`·`plugin add domain:`에서도 사용 → 제거 시 셋 다 영향 | `domains.py:36`(호출 `:100/:120/:189`) | codex 정정 반영 |

---

## 2. 결정 사항 (codex 판정 포함)

| 주제 | 결정 | codex |
|---|---|---|
| 중복 제거 방식 | **SQLite/CAS 기각** — 순수 DB 읽기는 AI 핫패스(page-cache 평문 읽기)를 느리게 함 | 동의 |
| canon 위치 | **글로벌, 불변 commit 키**, 다중버전 | 동의 |
| Part 2 — raw/compact | **합본(`compact.md`)만 보관, 낱장(`raw/`) 버림.** 문서별 byte offset+sha를 index에 기록 → `tait canon show`로 O(1)·검증가능 슬라이스 | SIMPLIFY |
| 도메인 위치 | **프로젝트별 복사**(node_modules식, 현행 유지). 글로벌(B)·pnpm하이브리드(C) 기각 | A 확정 |
| tree | **`tree.tar.gz` 압축 보관**(완전제거 아님) — 오프라인 도메인 추출 유지 | 동의 |
| 도메인→canon | 각 도메인이 `requires_canon.resolved_commit`로 **불변 commit 못박음**, 불일치 거부. canon은 도메인 없이도 독립 도달(도메인을 메인 진입점으로 만들지 **않음**) | 동의 |
| 커밋 파일 | **2파일**: `theorem.json`(의도) + `theorem.lock.json`(핀). 콘텐츠는 미커밋, init 시 fetch | two |
| 커스텀 콘텐츠 | **외부 GitHub 레포 = 의존성**(`source.type=git`). 프로젝트 내 디렉토리는 오서링 임시용만 | external-repo |
| 오버레이 | **명시적 레이어, 텍스트 머지 없음**(`extend`/`replace` + `target_sha256` 가드) | 동의 |

### 정확성 주의
compact 슬라이스는 `read_text(errors="replace")` + 말미 `\n\n`(`source.py:300`) 때문에 **원본 바이트와 100% 동일은 아님**. "정확성=AI 의미 보존"이면 무방, "바이트 충실"이면 `tree.tar.gz`가 원본 보존을 담당.

---

## 3. 목표 아키텍처 (end-state)

```
~/.theorem/                                  ← 글로벌(공유)
  canon/<repo-id>/<commit>/                  ← 불변 commit 키, 다중버전
    compact.md                               ← Part 2: 합본만
    index.json                               ← {path,title,desc,offset,length,sha256}
    source.tar.gz                            ← 원본(도메인 추출·바이트 충실)
    source.json                              ← {repo,ref,resolved_commit,hashes}
  memory/  config.json

<project>/                                   ← git 커밋 = 메타만
  theorem.json                               ← 사람이 쓰는 의도
  theorem.lock.json                          ← 고정 commit/hash(재현·멱등성)

<project>/.theorem/                          ← gitignore = 재생성 가능
  install.json                               ← 로컬 상태(절대경로 등, 구 manifest)
  domains/<name>/                            ← init 때 fetch+materialize
  cache/  memory/
```

---

## 4. 스키마

### `theorem.json` (커밋, 사람 편집)
```jsonc
{
  "schema": "tait-project/v1",
  "canon":   { "source": {"type":"git","url":".../canon.git"}, "version": "^1.4.0" },
  "domains": [
    { "name":"python", "source": {"type":"canon","path":"domain/python"}, "version":"^1.0.0" },
    { "name":"acme",   "source": {"type":"git","url":"git@github.com:acme/tait-domain-acme.git"}, "version":"^0.3.0" }
  ]
}
```

### `theorem.lock.json` (커밋, 생성)
```jsonc
{
  "schema": "tait-lock/v1",
  "spec_hash": "sha256:<theorem.json 정규화>",
  "canon": { "requested":"^1.4.0", "resolved_ref":"v1.4.2", "resolved_commit":"<40hex>",
             "repo_id":"the-ai-theorem-canon",
             "integrity": {"compact_sha256":"...","index_sha256":"..."} },
  "domains": [
    { "name":"acme", "source":{"type":"git","url":"..."}, "requested":"^0.3.0",
      "resolved_ref":"v0.3.1", "resolved_commit":"<40hex>",
      "requires_canon": {"resolved_commit":"<canon과 동일 40hex>"},
      "integrity": {"tree_sha256":"...","files":[{"path":"domain.json","sha256":"..."}]} }
  ]
}
```

### `index.json` (Part 2 확장 — 슬라이스용 offset/sha)
```jsonc
[ { "path":"glossary/foo.md", "title":"...", "description":"...",
    "bytes":1234, "compact_offset":5678, "compact_length":1234, "sha256":"..." } ]
```

### 커스텀 도메인 레포의 `domain.json`
```jsonc
{
  "schema": "tait-domain/v1",
  "name": "acme", "version": "0.3.1",
  "requires_canon": { "source":{"type":"git","url":".../canon.git"}, "resolved_commit":"<40hex>" },
  "content_root": "content",
  "overlays": [
    { "id":"acme-deploy", "mode":"extend",  "target":"knowledge/deployment.md", "path":"overlays/deployment.md" },
    { "id":"acme-config", "mode":"replace", "target":"theorem-config.md", "target_sha256":"...", "path":"overrides/theorem-config.md" }
  ]
}
```

---

## 5. 명령 흐름

| 명령 | 동작 |
|---|---|
| `tait init` (spec 없음) | `theorem.json` 스캐폴드 → 최신 허용 canon resolve → lock 작성 → canon 글로벌 빌드 + 도메인 materialize |
| `tait init` (lock 있음) | `install --locked`처럼; `spec_hash` 불일치면 거부 |
| `tait install` | spec↔lock 조정, 필요 시 lock 갱신 |
| `tait install --locked` | lock의 정확한 commit·hash로만 설치, 변경 없음(CI·재현) |
| `tait update` | 허용 범위(`^1.4.0`) **재해석** → lock 재작성 → 재설치 |
| `tait outdated` | 설치 commit vs 최신 허용 비교 |
| `tait canon show <path>` | index의 offset/length로 compact에서 O(1) 슬라이스 출력(+sha 검증). 폴백·CI용 |
| `tait domain add <git\|canon> --version <range>` | spec 갱신 → resolve → fetch → 검증 → `.theorem/domains/<name>` materialize |
| `tait domain scaffold <name> --repo <url> --canon <commit>` | 커스텀 도메인 레포 골격 생성 |
| `tait domain validate` | 레이아웃·overlay target 경로/해시·`requires_canon` 검증 |

**도메인 fetch 순서**(오프라인·멱등성): ① 로컬 `source.tar.gz` 추출 → ② 레거시 `tree/` → ③ 불변 commit 네트워크 fetch → ④ 움직이는 태그만 있으면 명확히 실패.

---

## 6. 오버레이 모델 — "명시적 레이어, 머지 없음"

canon 산출물은 **절대 변형하지 않음**. 컨텍스트 빌드 시 레이어로 합성:

1. 잠긴 canon `compact/index` 해시 검증 → 도메인 파일 해시 검증.
2. `requires_canon.resolved_commit` ≠ 활성 canon → 도메인 **거부**.
3. canon 문서별:
   - 오버레이 없음 → canon 그대로
   - `replace` → **`target_sha256`이 잠긴 canon 문서와 일치할 때만** 교체 블록 방출
   - `extend` → 대상 문서 뒤에 추가
4. 도메인 일반 문서 → canon 문서 뒤, (도메인 순서, path) 정렬.
5. 같은 대상에 `replace` 2개 = **에러**. `extend` 다수는 (도메인 순서, id/path)로 정렬.

→ canon 버전이 올라가 `target_sha256`이 깨지면 **조용한 오염 대신 명시적 실패** → 사용자가 오버레이 갱신.

---

## 7. 실패 모드 + 완화

| 상황 | 처리 |
|---|---|
| spec 변경, lock 미갱신 | `install --locked`/`init`이 lock drift로 실패 |
| 도메인이 다른 canon commit 요구 | materialize 전 거부 |
| 오버레이 target 경로 없음 | resolve/update 중 실패 |
| 오버레이 target sha 불일치 | 실패; 새 canon 기준으로 오버레이 갱신 요구 |
| 두 도메인이 같은 canon 문서 replace | 실패; 명시적 제거/통합 요구 |
| 움직이는 브랜치로 resolve | lock에 commit 기록, locked 설치는 브랜치 추종 안 함 |
| private 레포 미인증 | SSH/`GITHUB_TOKEN` 안내하며 실패. 자격증명은 lock·remote에 **미저장** |
| fetch 후 해시 불일치 | 하드 실패 + 스테이징 materialize 삭제 |

---

## 8. 구현 계획 (파일별, 단계)

### P0 — 멱등성 토대 (선행) ✅ 구현 완료 (2026-06-23)
- [x] `release.resolve_commit(url, ref)` — GitHub API `commits/{ref}` → 40-hex SHA(없으면 None).
- [x] `source.commit_from_tree(tree)` — git 체크아웃 tree의 `rev-parse HEAD`(tarball/local은 None).
- [x] `installer.install`: 캐시 키 = **commit(알면) else `sanitize_version(ref)` 폴백**. 업프런트
      API resolve로 cache-hit 시 재fetch 회피. `source.json`(ref↔commit 기록) 기록.
- [x] manifest `theorem-manifest/v3`: `canon_commit` + `canon_cache_key` 추가(`canon_version`은 표시용 유지).
- [x] `domains.cached_tree`·`store.discover_installed`·`cli status` = cache_key 기반(+ ref 표시).
- [x] 테스트: 기존 74개 통과 + commit-키잉 신규 케이스. resolve_commit 모킹으로 네트워크 차단.
- [x] 검증: 로컬 git 소스 2회 설치 → **동일 commit 디렉토리 하나로 수렴**(멱등성).
- 비고: `remove --global <repo-id>@<key>`의 `<key>`가 이제 commit. P1에서 lock 기반으로 정리 예정.

### P1 — 커밋 파일 2종 + 흐름
- [ ] `theorem.json`/`theorem.lock.json` 리더/라이터(`spec_hash`·정규화). 구 `manifest.json` → `.theorem/install.json`(미커밋).
- [ ] `cli.py`: `init`/`install`/`install --locked`/`update` 흐름을 lock 기준으로 재배선(`cmd_update` `cli.py:345`).

### P2 — Part 2(합본 단일화)
- [ ] `source.py build_core`: `raw/` 미보관, `compact.md` + offset/sha 포함 `index.json`만 생성.
      `tree/` → `source.tar.gz` 보관.
- [ ] `source.py`: `extract_doc(compact, index, path)` 슬라이스 헬퍼(offset 우선, 구분선 폴백).
- [ ] `cli.py`: `tait canon show <path>` / `--all`.
- [ ] `agents.py`: 룰을 "`core/raw/<doc>` 읽기" → "`tait canon show <doc>`"로 변경(`agents.py:227`).

### P3 — 도메인 의존성화 + 오프라인
- [ ] `domains.py`: `cached_tree`(`:36`)를 `source.tar.gz` 추출 기반으로. `domain_index.json` 생성(빠른 `list`).
- [ ] `domain add`가 `theorem.json`/lock 갱신 + commit 핀 + 해시 검증 후 materialize.

### P4 — 커스텀 콘텐츠(외부 레포 + 오버레이)
- [ ] `source.type=git` 도메인 fetch(SSH/`GITHUB_TOKEN` 임시 헤더).
- [ ] `domain scaffold`/`domain validate`.
- [ ] 컨텍스트 빌드에 오버레이 합성(§6) 적용.

### 권장 순서: **P0 → P1 → P2 → P3 → P4** (멱등성 토대 위에 dedup·context·커스텀을 순차로).

---

## 9. 범위 밖 / 기각된 대안

- **SQLite/CAS dedup 스토어** — 콜드 dedup엔 유리하나 AI 핫패스를 느리게 함. 버전당 1.3MB로 절대 규모도 작음 → 복잡도 초과. (버전을 매우 많이 쌓는 경우에만 재검토.)
- **글로벌 도메인 저장(B)** — dedup 이득 미미(원본이 이미 canon에 존재) + `core_path`식 절대경로 결합 재발.
- **pnpm 하이브리드(C)** — no-symlink + stdlib-only에서 복사로 수렴하거나 하드링크 취약.
- **도메인을 AI 메인 진입점으로** — canon이 도메인 종속이 되어, 도메인 없는 흔한 경우 canon 도달 불가.
- **콘텐츠를 프로젝트 git에 커밋** — 요구 (3) 위배 + 스테일 벤더 리스크.
