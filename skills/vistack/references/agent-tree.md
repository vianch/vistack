# Role ownership

Read this when assigning an unfamiliar role. The work runs on three levels. The owner is the human client. The coordinator is the main
session. Workers are independent lanes with one job each, and they run in parallel. On Codex
the roles are adopted in the thread, writers one after another (Host adapter), and the model
column does not apply.

| Layer | Role | Default model · effort | Job |
|---|---|---|---|
| Owner | the human client | human | sets requirements, corrects, answers fences, merges |
| Coordinator (main session) | router and `coordinator` | Opus 5.5 · xhigh | hears every owner requirement, plans, decides, delegates, reviews worker output, verifies evidence; writes only the state file, the ledger, and the session record |
| Fork layer | `laya-decision` | code | sharp forks run in code; split forks return to the main session |
| Explorer | `analyst` | opus · medium | reads the code |
| Researcher | `researcher` | opus · medium | pulls the docs |
| Worker, mechanical | `implementer`, `design-implementer` | sonnet · high | repetitive edits, basic utils, unit tests |
| Worker, complex | `senior-implementer` | opus · xhigh | data shapes, contracts, boundaries, hot paths |
| DevOps | `devops` | opus · medium | CI failures a slice did not cause, pipelines, environments, dependency and health audits, the read-only production check after a merge |
| Judgment roles | `groomer`, `planner`, `pr-author`, `unblocker` | opus · high; `pr-author` medium | tickets, slices, PRs from draft to ready, blockers |
| Crash hunting | `crash-hunter` | sonnet · high | boots the consuming repository's app on loopback against a disposable database, fuzzes it, and proves crashes and fixes by replay |
| Verification | `qa-verifier`, `health-check` | sonnet · medium, haiku | QA evidence, adversarial audit |
| Reporting | `report-writer` | sonnet · medium | renders one HTML page from state, ledger, diff, or a code map; never publishes |
| Design and review | `design-runner`, `reviewer`, `pr-reviewer`, `mention-responder` | opus · high, `mention-responder` medium | `architect` candidates, `interrogate` findings, `review-pr` findings, `review-watch` replies |
| Advisor | advisor tool, else `advisor` | Opus 5.5 | before a plan, when an error repeats, before done |

What crosses levels:

- Owner to coordinator: requests, kept verbatim; corrections; fence answers.
- Coordinator to owner: phase reports (Final report), fence questions
  (`skills/autonomy-has-fences/SKILL.md`), and merge decisions (Merge boundary).
- Coordinator and workers: a standalone brief goes down and a report with its evidence comes
  up (`skills/coordinate/SKILL.md`). A worker's question for the owner travels in that report.

| Job | Owning role |
|---|---|
| Analysis | `analyst` |
| Research | `researcher` |
| Advice and consult | the advisor at its checkpoints; `reviewer` through `interrogate` or `architect` |
| Development | `implementer`, `senior-implementer`, `design-implementer`, by tier |
| Carrying a PR from draft to ready to merge | each gate's owner in `skills/pr-to-merge/SKILL.md` |
| Addressing review comments | the slice's tier owner, through the project's `address-ai-reviews`; `pr-author` posts the replies |
| Answering comments that tag the operator on another author's PR | `mention-responder`, through `skills/review-watch/SKILL.md` |
| Feedback | the role that owns the mistaken work, through the per-correction pass in `skills/improve/SKILL.md` (Step 0); a repeated class goes to `/vistack:improve` |
| Fuzzing a local app, and replaying a crash or a fix's proof | `crash-hunter` |
| DevOps and project health | `devops`; `health-check` audits one diff, not the project |

