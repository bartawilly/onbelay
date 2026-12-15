# Receipt: install from the GitHub URL (2026-12-15)

Run after the repository went public, in an empty git repository with a temporary `HOME`, so no real agent config was touched.

| Command | Result |
|---|---|
| `claude plugin marketplace add bartawilly/onbelay` | Successfully added marketplace: onbelay |
| `claude plugin install onbelay@onbelay` | Successfully installed plugin: onbelay@onbelay (scope: user) |
| `npx skills add bartawilly/onbelay -y` | `.agents/skills/` holds autonomy, design-gate, evidence, grounding, memory, orchestration, review-loop, risk, setup, test-proof |

Not covered here: the Codex marketplace command against the URL, and setup inside a real project after a URL install (the local-path receipt covers setup).
