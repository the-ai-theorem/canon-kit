# Canon Authoring Guide

How to add or update content in the [the-ai-theorem/canon](https://github.com/the-ai-theorem/canon) submodule and ship it upstream.

The `canon/` directory in this repo is a git submodule pointing to the canon repository.
Edits are made directly inside `canon/`, then contributed upstream via a PR on that repo.

---

## 1. 환경설정 (Setup)

**Prerequisites**

| Tool | Purpose | Install |
|------|---------|---------|
| `git` | version control | system |
| `gh` | open PRs to canon | `brew install gh` → `gh auth login` |
| `bash` ≥ 3.2 | run scripts | macOS built-in |
| AI coding assistant | step 3 — author | Claude Code / Cursor / Gemini CLI / … |
| OpenAI Codex | step 4 — cross-verify (recommended) | [platform.openai.com/codex](https://platform.openai.com/codex) |

**Clone and verify**

```bash
git clone --recurse-submodules https://github.com/the-ai-theorem/canon-kit.git
cd canon-kit

# if you cloned without --recurse-submodules:
git submodule update --init

# install the dev CLI (or use a checkout: `uvx --from . tait ...`)
uv tool install .          # puts `tait` on PATH

# smoke-test: build core from the current canon/ submodule into an isolated store
THEOREM_GLOBAL_HOME=/tmp/canon-store tait install acme/canon --local canon --dest /tmp/canon-smoke
```

If the command exits cleanly the environment is ready (core built under
`/tmp/canon-store/canon/acme-canon/main/core/`).

---

## 2. 파트 선택 (Select the part to change)

> **Full network diagram** — see [`canon/knowledge/K00-architecture.md`](./canon/knowledge/K00-architecture.md)
> for the Mermaid diagram showing all document cross-references and the kit pipeline end-to-end.

`canon/` is divided into five parts. Pick the one closest to your change as the **primary target**.

| Part | File / directory | Controls | Touches |
|------|-----------------|----------|---------|
| **Core policy** | `canon/theorem-config.md` | Language, tone, abbreviation, output, agent behaviour | `canon/templates/`, `canon/glossary/` |
| **L1 template** | `canon/templates/` | The AGENTS.md every adopter gets | `canon/theorem-config.md` |
| **Knowledge** | `canon/knowledge/K##-*.md` | Operating knowledge docs | `canon/theorem-config.md`, `canon/templates/` |
| **Glossary** | `canon/glossary/_INDEX.md` | Canonical term definitions | `canon/theorem-config.md` |
| **Domain** | `canon/domain/<name>/` | Optional field-specific module | `canon/templates/` |

**Checklist before editing**

```
[ ] Which part is my primary change?
[ ] Does canon/theorem-config.md reference the file I'm editing?  → check §B/C cross-refs
[ ] Does canon/templates/AGENTS.template.md reference it?         → check §1 load priority list
[ ] Does the glossary need a new or updated term?
```

> **New domain?** Add `canon/domain/<name>/_DOMAIN.md` with the required frontmatter (`title`, `description`, `status`, `domain`), then verify `tait domain add <name>` picks it up (after a `tait install ... --local canon`).

---

## 3. AI와 함께 작성 (Write with AI)

Install the current `canon/` submodule into a scratch project so the AI coding assistant
picks up the canon automatically.

```bash
# isolate the global store so authoring never touches your real ~/.theorem
export THEOREM_GLOBAL_HOME=/tmp/canon-store

# 1. install the current canon/ submodule into a scratch project
tait install acme/canon --local canon --dest /tmp/canon-draft

# 2. generate agent rules from the canon
tait init --services claude --dest /tmp/canon-draft   # or cursor / gemini / copilot

# 3. open the scratch project in your editor / IDE
code /tmp/canon-draft   # or open in Cursor, etc.
```

The generated `AGENTS.md` (or equivalent) now loads the full canon as context.

**Authoring workflow**

```
cd canon/                                             # enter the submodule
edit <part>/<file>.md
      ↓
cd ..
bash scripts/validate-canon-layout.sh                 # catch missing dirs / frontmatter early
      ↓
rebuild scratch install to preview:
  tait update --local "$PWD/canon" --dest /tmp/canon-draft
      ↓
check core.compact.md looks right (core lives in the global store):
  grep 'your new section' /tmp/canon-store/canon/acme-canon/main/core/core.compact.md
      ↓
iterate until satisfied
      ↓
→ Step 4: cross-verify with Codex before deploying
```

**Frontmatter every `.md` file must have**

```yaml
---
title: <short title>
description: <one-line summary — used in index.json and agent selective loading>
status: canonical   # or: draft | deprecated
---
```

**Cross-reference style** — use relative Markdown links within `canon/`:

```markdown
See [`theorem-config.md`](../theorem-config.md) §A for the machine-readable defaults.
```

---

## 4. 교차 검증 (Cross-verify with Codex)

The documents authored in Step 3 are reviewed by **OpenAI Codex** — an independent AI agent
from a different vendor. Because Codex has no knowledge of what was written in Step 3, it
brings a genuinely independent perspective. This satisfies **K02 R1** (require ≥ 2 independent
sources) from the canon itself.

**Codex prompt**

Point Codex at the `canon/` directory (or the canon repo directly) and paste the following:

```
Review the files in the canon/ directory (the-ai-theorem/canon).

First read canon/theorem-config.md §A (the YAML block) — treat it as the reference standard.
Then check every .md file against these criteria:

1. Frontmatter    — every .md file has title, description, and status keys
2. Cross-refs     — all Markdown links point to paths that actually exist within canon/
3. Schema keys    — when other files reference keys from theorem-config.md §A,
                    the key names match exactly
4. Load order     — the sequence in templates/AGENTS.template.md §1 matches
                    the canon/ directory structure
5. Style          — no sentences contradict tone: professional and verbosity: concise
                    (from theorem-config.md §A)

Output each finding as:  file path | issue | suggested fix
If no issues are found, list which criteria were checked and confirm all passed.
```

**Handling findings**

| Outcome | Action |
|---------|--------|
| Codex finds issues | Return to Step 3, fix in `canon/`, re-run `validate-canon-layout.sh` |
| Codex and writing AI disagree | The more conservative/restrictive reading wins |
| No issues found | Proceed to Step 5 |

**Fallback — if Codex is not available**

Open a fresh session with a different AI model and use the same prompt above. The key
requirement is that the verifier has **no prior context** from the authoring session.

---

## 5. 배포 (Deploy — open a PR on the-ai-theorem/canon)

Changes are contributed directly from the `canon/` submodule.

```bash
cd canon

# 1. verify the layout is clean
bash ../scripts/validate-canon-layout.sh

# 2. commit your changes inside the submodule
git checkout -b content/<short-description>
git add .
git commit -m "content: <short description>"
git push origin content/<short-description>

# 3. open PR on the-ai-theorem/canon
gh pr create --title "content: <short description>" \
             --body "Summary of changes and motivation."
```

**After the PR is merged on canon:**

```bash
cd ..                            # back in canon-kit root

# 4. update the submodule pointer to the new canon commit/tag
git submodule update --remote canon
git add canon
git commit -m "chore: update canon submodule to <new-tag>"

# 5. update CANON_VERSION if canon cut a new release tag
echo "v<new-tag>" > CANON_VERSION
git add CANON_VERSION
git commit -m "chore: bump CANON_VERSION to <new-tag>"

# 6. run the full selfcheck
bash scripts/selfcheck.sh

# 7. cut a new canon-kit release if the content change is significant
# (see RELEASE.md)
```

---

## Quick reference

```bash
# clone with submodule
git clone --recurse-submodules https://github.com/the-ai-theorem/canon-kit.git

# initialise submodule in existing clone
git submodule update --init

# validate canon/ layout
bash scripts/validate-canon-layout.sh

# preview how a specific file ends up in core.compact.md
THEOREM_GLOBAL_HOME=/tmp/preview-store tait install acme/canon --local canon --dest /tmp/preview && \
  grep -A20 'canon:file path=<your-file>' /tmp/preview-store/canon/acme-canon/main/core/core.compact.md

# pull latest canon changes into the submodule
git submodule update --remote canon
```

**Authoring checklist**

```
[ ] Step 1 — environment ready (git submodule init, gh auth, AI assistant)
[ ] Step 2 — primary part identified; connected parts checked
[ ] Step 3 — written with AI in canon/; validate-canon-layout.sh passes
[ ] Step 4 — cross-verified with Codex (or fallback: fresh session, different model)
[ ] Step 5 — PR opened on the-ai-theorem/canon; after merge, submodule pointer updated
```
