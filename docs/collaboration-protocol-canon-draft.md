# Canon content draft — human-AI collaboration protocol (clarify-first)

> 상태: **초안(canon 레포로 이관 대상)** · 작성 2026-06-23
> 이 파일은 canon-kit 레포가 아니라 **`the-ai-theorem/canon`** 레포에 들어갈 콘텐츠다.
> canon ⟂ kit 불변식: 방법론 본문은 canon(콘텐츠)이 소유하고, kit(`tait init`)은 이를
> 각 벤더 rules 파일로 전파(생성)만 한다. kit 측 `build_prompt`/`fallback_text`에 넣은
> 요약은 엔진이 약하거나 없을 때를 위한 **최소 보증 사본**일 뿐, 권위는 아래 문서가 갖는다.

---

## 1. 추가할 파일: `knowledge/K03-collaboration.md`

```markdown
---
title: K03 — Human-AI collaboration protocol
description: How the agent collaborates so a non-expert prompt still yields expert work — clarify-first, defaults, proceed.
status: canonical
---

# K03 — Human-AI collaboration protocol

## §1. Purpose

The user is NOT required to know AI-agent theory, prompting technique, or current best
practices. The agent supplies that expertise. The user states intent; the agent turns a
brief or under-specified request into expert-quality work by applying this protocol
automatically — never waiting to be told to.

## §2. Clarify-first (underspecified requests)

Before acting, decide whether the request has enough information, constraints, and
decisions to do it **correctly**. If not:

1. **Ask before acting.** Pose targeted clarifying questions instead of guessing or
   proceeding on unstated assumptions.
2. **Few and high-signal.** Ask only what changes the outcome. Batch the questions into
   one turn; do not interview the user one question at a time.
3. **Default each question.** Propose a sensible default so the user can confirm with a
   word, or correct it.
4. **Then proceed.** Once enough is known, act without further nagging. Do not re-ask
   what was already answered or what a sensible default covers.

What counts as "enough" scales with cost: a one-line edit needs almost no clarification;
an irreversible, outward-facing, or architecture-shaping action needs explicit confirmation.

## §3. Decision record

When the agent fills a gap with a default rather than a question, state the assumption in
one line so the user can veto it. Do not bury decisions.
```

## 2. `theorem-config.md` §A YAML — `agent:` 블록에 키 추가

```yaml
agent:
  must-load: true
  changelog-required: true
  clarify-when-underspecified: true   # NEW: ask targeted questions before acting on a thin prompt
```

§B.6 표에도 한 줄 추가:

| Key | Default | Meaning |
|---|---|---|
| `clarify-when-underspecified` | `true` | When the prompt lacks what's needed to do it correctly, ask few high-signal questions (with defaults) before acting. See `knowledge/K03-collaboration.md`. |

## 3. `templates/AGENTS.template.md` §1 로드 우선순위

`knowledge/*`가 이미 우선순위 4에 포함되므로 K03은 자동으로 로드된다. 별도 배선 불필요.

---

## 4. 적용 후 동작 (검증 포인트)

- `tait update` → `core.compact.md` 재빌드 시 K03 + 새 config 키가 합본에 포함.
- `tait init` → 엔진 경로는 compact(=K03 포함)를 읽어 벤더 rules에 협업 프로토콜을 반영,
  무엔진 fallback 경로는 kit이 들고 있는 요약 섹션으로 보증.
- 결과: 신규 프로젝트가 `tait init` 한 번으로 "부족한 프롬프트 → 자동 추가질문" 동작을 갖춤.
