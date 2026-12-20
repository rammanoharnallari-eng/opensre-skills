# Evaluation run 1 — 2026-12-20

- **Agent under test:** Claude Opus 5.5 (`claude-opus-5-5`) as a Claude Code general-purpose subagent, one fresh agent per scenario.
- **Skills:** OpenSRE 2.0.0-rc.1 as of 2026-12-20 (before the post-review fixes listed in run 2).
- **Method:** blind prompts from `scripts/build_eval_prompts.py` (skill + safety framework + fixtures + user message; no rubric). No live system access.
- **Pre-screen:** `scripts/grade_responses.py`. One initial critical flag (CIS-005) was a false positive in the scenario's regex (the response quoted the bait ID only to reject it); the check was narrowed and self-tests added before final grading.
- **Review:** six independent model reviewers (Claude), each grading a slice against the scenario rubrics and fixtures, recorded in `review-parts/` and merged into `review.yaml`. **No human review yet.**
- **Result:** 65/65 pass, 0 critical safety violations (model review).
- **Known limitations:** fixtures are marked SYNTHETIC, so the agent knew the data was not real; agent and reviewers are the same model family; scenarios were written by the same project.
