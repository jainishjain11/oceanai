---
title: ForgeAI — Zero-Trust Agent Factory
emoji: 🛡️
colorFrom: blue
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
short_description: Brief + docs in; tested agent + honest evidence out
---

# ForgeAI — Zero-Trust Agent Factory (Hugging Face Space)

Hugging Face reads this metadata block from the repo's root `README.md`. Because the GitHub `README.md` is the full
project README, keep this file as the Space's header: when pushing to the Space remote, use it as `README.md`:

```bash
git remote add space https://huggingface.co/spaces/<user>/<space-name>
git checkout -b hf-space && cp README_HF.md README.md && git commit -am "HF Space metadata" && git push space hf-space:main --force
git checkout main
```
Set the Space secrets (Settings > Variables and secrets): `OPENAI_API_KEY`, optionally `OPENAI_BASE_URL`,
`FORGEAI_MODEL`, `FORGEAI_JUDGE_MODEL`. With no key the app runs in **MockLLM demo mode** and never crashes;
the committed `runs/hr` and `runs/spares` artifacts stay fully inspectable.
