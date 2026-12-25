# Playbooks, agents and skills

[Back to viStack](../../README.md) · [Playbooks](#playbooks) · [Agents](#agents) · [Specialist skills](#specialist-skills)

## Playbooks

Describe the outcome you want. The [router](../../skills/vistack/SKILL.md#step-2-match-exactly-one-playbook)
selects one playbook and copies its steps in order. Each link opens the checklist.

| Playbook | When to use it |
| --- | --- |
| [`usage`](../../skills/vistack/playbooks/usage.md) | Get a checklist or ask about one step with `usage: <topic>`. |
| [`intake`](../../skills/vistack/playbooks/intake.md) | Turn an idea or incomplete ticket into a request with checkable criteria. |
| [`investigation`](../../skills/vistack/playbooks/investigation.md) | Trace a problem and recommend a change without editing the code. |
| [`feature`](../../skills/vistack/playbooks/feature.md) | Add behavior with specified acceptance criteria. |
| [`bug-fix`](../../skills/vistack/playbooks/bug-fix.md) | Reproduce incorrect behavior, fix it and replay the failure. |
| [`refactor`](../../skills/vistack/playbooks/refactor.md) | Change the structure while preserving behavior. |
| [`design-implementation`](../../skills/vistack/playbooks/design-implementation.md) | Implement a design using Figma as the source. |
| [`perf-issue`](../../skills/vistack/playbooks/perf-issue.md) | Measure a bottleneck and verify one fix. |
| [`prototype`](../../skills/vistack/playbooks/prototype.md) | Run a throwaway experiment to settle a question. |
| [`multi-phase-plan`](../../skills/vistack/playbooks/multi-phase-plan.md) | Plan a large change that spans several phases. |
| [`pr-stack`](../../skills/vistack/playbooks/pr-stack.md) | Carry your finished branch or open PR to ready to merge, as one PR or a stack. |
| [`qa-verification`](../../skills/vistack/playbooks/qa-verification.md) | Check a PR against its own preview or approved QA environment. |
| [`autopilot-stack`](../../skills/vistack/playbooks/autopilot-stack.md) | Take one groomed ticket to PRs that are ready to merge. |
| [`autopilot-full`](../../skills/vistack/playbooks/autopilot-full.md) | Process a queue of independent PRs, with one owner per item. |
| [`overnight`](../../skills/vistack/playbooks/overnight.md) | Hand off a task or bounded queue with explicit permissions and a stopping rule. |
| [`maintenance`](../../skills/vistack/playbooks/maintenance.md) | Choose one change that reduces the risk of a production incident. |
| [`crash-hunt`](../../skills/vistack/playbooks/crash-hunt.md) | Test a local app with malformed requests, replay crashes and fix one new crash. |
| [`blocker`](../../skills/vistack/playbooks/blocker.md) | Resolve a specific obstacle in a run. |
| [`babysit`](../../skills/vistack/playbooks/babysit.md) | Check progress and recover stalled work. |
| [`pause-safely`](../../skills/vistack/playbooks/pause-safely.md) | Save a checkpoint and release shared resources. |
| [`session-pickup`](../../skills/vistack/playbooks/session-pickup.md) | Reconstruct a run from disk and resume it. |
| [`worktree-cleanup`](../../skills/vistack/playbooks/worktree-cleanup.md) | Check which worktrees can be retired. |
| [`html-report`](../../skills/vistack/playbooks/html-report.md) | Produce a self-contained page, chart or diagram. |
| [`authoring-skill`](../../skills/vistack/playbooks/authoring-skill.md) | Create or change a workflow contract. |
| [`automate-me`](../../skills/vistack/playbooks/automate-me.md) | Turn working preferences into a reusable skill. |
| [`agent-design`](../../skills/vistack/playbooks/agent-design.md) | Design an agent and verify that its host loads it. |
| [`improve`](../../skills/vistack/playbooks/improve.md) | Prevent a repeated mistake with a rule, type, check or test. |

## Agents

On Claude Code, each agent file defines its default model and effort. The
[dispatch rules](../../skills/coordinate/SKILL.md#dispatch-rules) explain when a
task can use a different model. [Codex](codex.md#use-it) adopts the same role
contracts in the thread for worktree edits. See [role ownership](../../skills/vistack/references/agent-tree.md)
for what each role passes to the next.

| Agent | Responsibility |
| --- | --- |
| [`coordinator`](../../agents/coordinator.md) | Assigns work, records state and checks progress. |
| [`groomer`](../../agents/groomer.md) | Clarifies a ticket and checks readiness. |
| [`analyst`](../../agents/analyst.md) | Traces code paths and test coverage. |
| [`researcher`](../../agents/researcher.md) | Checks documentation against installed versions. |
| [`planner`](../../agents/planner.md) | Defines changes, dependencies, file ownership and checks. |
| [`implementer`](../../agents/implementer.md) | Makes one change that follows an established pattern. |
| [`senior-implementer`](../../agents/senior-implementer.md) | Handles changes to contracts, data shapes and other complex work. |
| [`design-implementer`](../../agents/design-implementer.md) | Implements Figma frames and documents deviations. |
| [`unblocker`](../../agents/unblocker.md) | Tests hypotheses and records the attempts. |
| [`devops`](../../agents/devops.md) | Investigates pipelines, environments and CI failures outside the change. |
| [`crash-hunter`](../../agents/crash-hunter.md) | Reproduces crashes in a disposable local environment. |
| [`pr-author`](../../agents/pr-author.md) | Opens drafts, arranges the stack, marks PRs ready, requests reviewers and answers review threads. |
| [`qa-verifier`](../../agents/qa-verifier.md) | Runs scenarios on the target and captures evidence. |
| [`health-check`](../../agents/health-check.md) | Checks the diff and evidence against each acceptance criterion. |
| [`advisor`](../../agents/advisor.md) | Reviews a large plan, a repeated error or the conclusion of a long run. |
| [`design-runner`](../../agents/design-runner.md) | Proposes an independent design option. |
| [`reviewer`](../../agents/reviewer.md) | Reviews a change or compares design options. |
| [`pr-reviewer`](../../agents/pr-reviewer.md) | Drafts findings for another author's PR. |
| [`mention-responder`](../../agents/mention-responder.md) | Drafts a reply or flags a question that needs you. |
| [`report-writer`](../../agents/report-writer.md) | Builds a self-contained HTML page using the recorded sources. |
| [`agent-designer`](../../agents/agent-designer.md) | Designs a new agent and verifies that it loads. |

## Specialist skills

A playbook can call a skill for one step. Use the namespaced skill name to ask for
that step directly, for example `/vistack:handoff` or `$vistack:handoff`.

| Skill | Task |
| --- | --- |
| [`understanding`](../../skills/understanding/SKILL.md) | Ask about a term, trace earlier decisions or walk through a plan. |
| [`understanding-with-docs`](../../skills/understanding-with-docs/SKILL.md) | Build a glossary or record architecture decisions. |
| [`architect`](../../skills/architect/SKILL.md) | Compare designs before implementation. |
| [`figma-sync`](../../skills/figma-sync/SKILL.md) | Read the source frames, tokens and components. |
| [`prompt-enhancer`](../../skills/prompt-enhancer/SKILL.md) | Clarify a request or brief while preserving scope. |
| [`coordinate`](../../skills/coordinate/SKILL.md) | Manage assignments, worktrees and evidence. |
| [`slice-plan`](../../skills/slice-plan/SKILL.md) | Define independent changes and check for conflicting writes. |
| [`unblock`](../../skills/unblock/SKILL.md) | Work through a blocker with bounded retries. |
| [`stack-split`](../../skills/stack-split/SKILL.md) | Split an oversized change into dependent PRs. |
| [`session-ledger`](../../skills/session-ledger/SKILL.md) | Keep the session record on the issue up to date. |
| [`handoff`](../../skills/handoff/SKILL.md) | Write or resume a handoff across hosts. |
| [`visualizer`](../../skills/visualizer/SKILL.md) | Start, check or stop the workflow observer. |
| [`overnight`](../../skills/overnight/SKILL.md) | Record the scope and stopping rule for unattended work. |
| [`show-me-your-work`](../../skills/show-me-your-work/SKILL.md) | Audit progress against the overnight ledger. |
| [`routine-healthcheck`](../../skills/routine-healthcheck/SKILL.md) | Install or manage repository routines. |
| [`maintenance`](../../skills/maintenance/SKILL.md) | Select a preventive change by incident risk. |
| [`crash-hunt`](../../skills/crash-hunt/SKILL.md) | Look for reproducible crashes on loopback. |
| [`qa-verify`](../../skills/qa-verify/SKILL.md) | Map each QA scenario to the changed code. |
| [`qa-video`](../../skills/qa-video/SKILL.md) | Record browser scenarios with chapters and screenshots. |
| [`swarm`](../../skills/swarm/SKILL.md) | Run independent verification in parallel. |
| [`pr-to-merge`](../../skills/pr-to-merge/SKILL.md) | Carry your own PR from draft to ready to merge, or through one gate of it. |
| [`interrogate`](../../skills/interrogate/SKILL.md) | Ask independent reviewers to challenge your own change. |
| [`review-pr`](../../skills/review-pr/SKILL.md) | Review another author's work, with posting, pending and private feedback modes. |
| [`review-watch`](../../skills/review-watch/SKILL.md) | Monitor review requests and mentions. Enabling it authorizes posting. |
| [`pruning-comments`](../../skills/pruning-comments/SKILL.md) | Check whether code comments explain decisions. |
| [`token-guard`](../../skills/token-guard/SKILL.md) | Check agent-written file sizes or install a pre-commit check. |
| [`html-report`](../../skills/html-report/SKILL.md) | Build a page from evidence or a run ledger. |
| [`user-performance`](../../skills/user-performance/SKILL.md) | Chart your commits, PRs and reviews over a period. |
| [`transcript-healthcheck`](../../skills/transcript-healthcheck/SKILL.md) | Inspect session transcripts for workflow problems. |
| [`automate-me`](../../skills/automate-me/SKILL.md) | Capture a personal workflow. |
| [`design-agent`](../../skills/design-agent/SKILL.md) | Create an agent for a specific job. |
| [`improve`](../../skills/improve/SKILL.md) | Turn recurring mistakes into checks. `correct` is an alias. |
| [`build-the-lever`](../../skills/build-the-lever/SKILL.md) | Leave a repeatable check for the next change. |
| [`unslop`](../../skills/unslop/SKILL.md) | Edit prose for specificity. |
| [`advisor`](../../skills/advisor/SKILL.md) | Check when and how to ask for independent advice. |
| [`laya-decision`](../../skills/laya-decision/SKILL.md) | Get a recommendation for a bounded choice. |

See also the [principles index](../../skills/vistack/principles/index.md),
[design guide](design.md) and [contract writing guide](writing-contracts.md).
