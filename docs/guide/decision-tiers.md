# Decision model tiers

The models the ladder asks on split forks, how each is opted in, and what was measured.
[Setup and switches](decision-engine.md) · [Schema and decision types](decision-schema.md)

## Protocol and model references

The integration follows the published interfaces.

| Reference | Finding used here |
|---|---|
| [TypeSafe API](https://docs.typesafe.ai/api) | Jev serves the System One protocol at `POST https://api.typesafe.ai/v1/systemone` with a bearer key. Jev 1.13 costs $0.042 per million input tokens; output tokens are free. |
| [Ollama System One API](https://docs.ollama.com/api/systemone) | Ollama serves the same System One protocol at `POST /v1/systemone`, with no key. |
| [Ollama decision capability](https://docs.ollama.com/capabilities/decision) | Decision models answer typed questions instead of generating text; choice questions take 2 to 26 options. |
| [Ollama decision models announcement](https://ollama.com/blog/ollama-now-supports-jev-style-decision-models) | Ollama loads a decision model like any other and keeps it resident for the `keep_alive` window. |
| [`clef-flash` on Ollama](https://ollama.com/library/clef-flash) | Cloudflare's 9B decision model, post-trained from Qwen3.5-9B, Apache-2.0: 10.9 GB at Q8_0, a 16,384-token default window, and the `decision` capability. It needs Ollama 0.35.1 or newer and answers only System One requests. |
| [TypeSafe patterns](https://docs.typesafe.ai/patterns) | Keep deterministic work in code, ask narrow independent questions, and gate actions on confidence per consequence. |

The model is not trained on viStack-specific outcomes, so historical overrides and final
outcomes are recorded for evaluation rather than treated as automatic retraining data.

## Hosted fork tier: Jev

[Jev](https://docs.typesafe.ai/models) is TypeSafe's hosted System One model. It answers the
same typed questions as the Ollama model. On 2026-09-29, on the 80 labelled scenarios the set
held then, it settled 7 of the 10 split forks, all correctly, and left the other 3 split for the
main session. It is opt-in, because it sends the bounded, redacted decision state to TypeSafe:

```bash
python3 /path/to/vistack/scripts/vistack-decision.py decisions on --jev   # this project
export VISTACK_LAYA_JEV=1                               # every project in this shell
```

The key is read from `TYPESAFE_API_KEY`, then `TYPESAFE_KEY`, and never written to a file. An
opted-in Jev leads the ladder: it answers a split fork in about 350 ms warm and about 0.5 s
from a cold CLI call, and the Ollama model is asked only when Jev cannot answer. Without Jev,
the Ollama model leads. TypeSafe publishes no balance endpoint, so a 401, 402, or 403 is
taken to mean the key or credits are gone: Jev is skipped for an hour, recorded in
`~/.cache/vistack/jev-status.json`, and the Ollama model answers instead. A 429 or 529 is a
normal transient failure. While the switch is on, `decisions status --probe` makes one
single-question call to prove the key and remaining credits. That call is billed.

**Confidence is a margin.** Jev's choice confidence is the margin between its top two
probabilities, so a .73 and .27 split reads .46 (a live probe), while real slices read 1.0
and .98. It is not the chance of being right, and it is not Ollama's entropy scale, below.
The 0.65 floor stays: letting Jev override a sharp policy answer was wrong 6 of 6 times, so
any floor change goes through the held-out hillclimb in `docs/guide/fork-questions.md`,
not an edit to the number.

The TypeSafe agent skill is not installed: both of its install paths clone from a GitHub
organisation outside the allowed origin realm. This adapter follows the published API
documentation instead.

## Hosted fork tier: Cloudflare Workers AI

Cloudflare serves the same 9B decision model as `@cf/cloudflare/clef-flash` on Workers AI. It
sits between Jev and Ollama. It is opt-in, because it sends the bounded, redacted decision
state to Cloudflare, as Jev does and Ollama does not:

```bash
python3 /path/to/vistack/scripts/vistack-decision.py decisions on --cloudflare   # this project; --no-cloudflare turns it off
export VISTACK_LAYA_CLOUDFLARE=1                               # every project in this shell
```

`--backend cloudflare` and `--fallback cloudflare` select it on the engine commands, and the
switch file key is `"cloudflare": true`, which counts only after `decisions on --cloudflare`.
Credentials alone do not opt in.

**Credentials** come from the environment only and are never written to the switch file:
`CLOUDFLARE_API_TOKEN` (or `CLOUDFLARE_AUTH_TOKEN`) and `CLOUDFLARE_ACCOUNT_ID`. The token needs
`Workers AI · Read` and `Workers AI · Edit` on the account. Create it in the dashboard under
AI -> Workers AI -> Use REST API -> Create a Workers AI API Token, or under My Profile -> API
Tokens with the Workers AI template; Account Resources must include the account. A token with
no account resources still reports "active" at `/user/tokens/verify`, yet `/ai/run` returns 401
code 10000.

**Cost guard.** Workers AI gives 10,000 Neurons a day free, reset at 00:00 UTC
([pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/)); `clef-flash`
costs 8,182 Neurons per million input tokens. A machine-wide ledger at
`~/.cache/vistack/cloudflare-status.json` reserves an upper-bound estimate before each call and
reconciles to the reported usage after it. The default daily cap is 9,000 Neurons;
`VISTACK_LAYA_CLOUDFLARE_DAILY_NEURONS` may lower it, never above 10,000. The local count sees
only this machine, while the allocation is per account, so Cloudflare's own refusal is
authoritative:

| Response | Meaning | Effect |
|---|---|---|
| 429 code 3036 | "Daily free allocation of 10,000 neurons exceeded" | tier parked until 00:00 UTC |
| 403 code 5035 | the model requires Workers Paid | tier refused for an hour |
| auth failure | token or account wrong | tier refused for an hour |
| 429 code 3040 | capacity | transient; the fork moves on |

When the cap is reached or Cloudflare refuses, the tier sends nothing and split forks go to the
Ollama `clef-flash`.

**Measured 2026-10-05:** one live decision with 217 input tokens took 0.77 s and cost about 1.8
Neurons (output tokens 0), so the 9,000 cap covers several thousand forks a day at the
6,000-character state limit.

**Floor.** The tier keeps an answer only at 0.85 confidence, inherited from the Ollama
`clef-flash` measurements (same weights). It is not yet measured on Workers AI; re-measure with
`python3 scripts/evaluate-laya.py --backend cloudflare --check`, run from a viStack checkout.

`decisions status` shows a `cloudflare` block: `enabled`, `token` (bool), `account` (bool),
`model`, `min_confidence`, and `budget` (`day`, `used`, `cap`, `free_allocation`, `remaining`,
`calls`, `resets_at`, `exhausted`, `refused`). A fork answered here shows as
`cloudflare:clef-flash` in status and history. `--probe` makes one tiny Cloudflare call, only
when the switch is on and the tier is opted in.

## Local fork tier: Ollama

[Ollama](https://ollama.com) serves decision models through `POST /v1/systemone`, the same
System One protocol Jev speaks. It needs no key, and the decision state stays on the
machine unless the server URL names another one. The one supported model is [`clef-flash`](https://ollama.com/library/clef-flash).
`laya/ollama_models.py` holds the supported list and the facts measured for each model.
Install Ollama 0.35.1 or newer, pull the model, and opt in:

```bash
ollama pull clef-flash
python3 /path/to/vistack/scripts/vistack-decision.py decisions on --ollama-model clef-flash
```

`clef-flash:latest` and `clef-flash:9b` name the same model. `--ollama-model` refuses any
other tag and names the fix; `none` turns the tier off. A model named by an older switch file
or shell profile does not stop the engine: the tier is unavailable on every fork, with the
fix as its reason, and `decisions status` names it too. `decisions on` writes the model to
the switch file, then loads it and reports `ollama.preloaded`. `/vistack:decisions-on` asks
whether to use it and pulls it when the user picks it.

### Place in the ladder

Ollama is last. It answers any fork Jev and Cloudflare left unsettled: unavailable, unsure, or
rejected by a gate. Without them, Ollama leads. Sharp forks never reach it.

### Threshold

`clef-flash` keeps an answer only at 0.85 confidence or higher; the other tiers use the
global 0.65. Its raw answers on 2026-10-05 over all 108 scenarios the set held then (163 rows now), before any gate:

| Confidence at least | Answers | Wrong |
|---|---|---|
| 0.65 | 46 | 2 |
| 0.75 | 37 | 1 |
| 0.85 | 23 | 0 |

The wrong answer at 0.827 sent `tier-mismatch`, evidenced complex work, to the mechanical
tier. The policy settles that fork itself, so the model is never asked it, and the tier gate
would reject the move if it were. A fork the scenarios do not cover may have neither guard,
which is what the floor is for. It costs one split fork: `file-override-gate`, answered
correctly at 0.79, stays with the main session.
`--ollama-min-confidence` and `VISTACK_LAYA_OLLAMA_MIN_CONFIDENCE` move the floor; the
stricter of it and `--min-confidence` applies. The evidence is 10 split forks, so re-measure
when the scenario set grows.

### Measurements

Measured on 2026-10-05 on an Apple M3 Pro with 36 GB, Ollama 0.35.1, and `clef-flash:latest`
(Q8_0), warm, on the 108 labelled scenarios `examples/laya/scenarios.jsonl` held then. Ten of
them were split forks.

| Ladder | Split forks settled | Wrong | Sharp precision | Sharp coverage | Latency per split fork |
|---|---|---|---|---|---|
| deterministic only | 0 of 10 | 0 | 98 of 98 | 90.7% | under 1 ms |
| `clef-flash` at the global 0.65 | 8 of 10 | 0 | 106 of 106 | 98.1% | 0.88-1.28 s, median 0.98 s |
| `clef-flash` at its 0.85 floor | 7 of 10 | 0 | 105 of 105 | 97.2% | 0.88-1.28 s, median 0.98 s |

At the floor, `tier-unclear`, `tool-inspect-file`, and `file-override-gate` stay split. Jev
then `clef-flash` was not measured, because every Jev call is billed; Jev alone settled 7 of
the 10.

### What it costs

- Disk: 10.9 GB.
- Memory: 14.2 GB while loaded, at the model's default 16,384-token window.
- Load: about 7 s cold. `decisions on` and `serve` pay it before the first fork.
- Time: as Jev's fallback, about 1 s only on the forks Jev did not settle. As the lead tier,
  every split fork pays it.

### Load and keep-alive

Every request carries `keep_alive`, default `30m`. Ollama cancels a model load when the
client disconnects, so a load cannot run in the background and be collected later. A decision
model refuses `POST /api/generate` with HTTP 400 ("does not support generate"), so the load
is one single-question System One call, made only when `/api/ps` shows the model is not
resident. The first decision after the keep-alive window pays the load. It runs before the
per-call timer starts, so it is never charged to the Ollama timeout: 8000 ms by default
(`--ollama-timeout-ms`). A call that exceeds the timeout falls to the next tier.

### State cap and overflow retry

The state sent to Ollama is capped at 6000 characters. The loaded model has its own token
window, 16,384 for `clef-flash` by default. When a prompt exceeds it, Ollama returns HTTP 400
with `prompt 0 has N tokens; expected 1-M`, and the adapter retries once with a smaller
state. A choice question with fewer than 2 options is dropped, because the API requires 2 to
26. A question naming a field or output the capped state does not carry is not asked, and a
state still over the cap is not sent.

### Confidence scale

Ollama returns `confidence = 1 - H(p) / ln N`, the entropy concentration of the answer
distribution. It is not calibrated correctness. For a two-option choice, p must be about
0.93 to reach 0.65 and about 0.98 to reach 0.85. The scales differ across tiers, so do not
retune `--min-confidence` globally from one tier's numbers. A noul between 0.4 and 0.6 means
the model cannot tell, and the fork stays split. A noul, confidence, probability, or score
that is not a finite number is no answer.

### Configuration

| Setting | Flag | Environment |
|---|---|---|
| Model tag | `--ollama-model` | `VISTACK_LAYA_OLLAMA_MODEL` |
| Server URL | `--ollama-url` | `VISTACK_LAYA_OLLAMA_URL` |
| Keep-alive | `--ollama-keep-alive` | `VISTACK_LAYA_OLLAMA_KEEP_ALIVE` |
| Timeout (ms) | `--ollama-timeout-ms` | `VISTACK_LAYA_OLLAMA_TIMEOUT_MS` |
| Threshold | `--ollama-min-confidence` | `VISTACK_LAYA_OLLAMA_MIN_CONFIDENCE` |

`OLLAMA_HOST` is honored when no URL is set, with the scheme optional. A server on this machine
is called directly, never through `http_proxy`. `decision` and `serve`
accept the five flags. `evaluate-laya.py` accepts all but `--ollama-keep-alive`.
`--backend ollama` runs Ollama alone, for evaluation.

## Measuring

Latency and correctness come from one run over the labelled scenarios in
`examples/laya/scenarios.jsonl`:

Run these from a viStack checkout:

```bash
python3 scripts/evaluate-laya.py --check
python3 scripts/evaluate-laya.py --backend ollama --ollama-model clef-flash --fallback none --raw
```

The report includes sharp precision, sharp coverage, per-type counts, every sharp mismatch,
and `assisted_ms` for each scenario. `--check` exits non-zero on a mismatch, and the unit
suite runs the same check for the deterministic policy. `--raw` also scores each tier's
first answer before any gate. The first split fork a cold model answers includes the load,
about 7 s for `clef-flash`, so read warm latency from the others.

On 2026-09-29 the 80 labelled scenarios gave: deterministic policy alone, 70 sharp forks,
all right (87.5% coverage); with Jev, 77 sharp, all right (96.25% coverage), the remaining
three split. Before two tool labels were made unambiguous, Jev picked `grep` for both at 0.99
confidence — the confidence gave no warning. The `clef-flash` run of 2026-10-05 is in the
Ollama section. Add a scenario for every corrected decision, and compare deterministic policy,
model recommendation, human choice, and final outcome before raising the confidence threshold
or enabling more automatic refinement.

A deterministic decision is policy and serialization only. On 2026-09-22, 25 decisions took
a warm p50 of 0.025 ms and a p95 of 0.054 ms, with a peak process RSS of 30,688 KB. With
history enabled, 3000 decisions took 0.56 s, and the mean of the last 100 appends was 0.20 ms.
`laya/tests/test_performance.py` holds the append cost flat.

History: 0.14.0 moved deterministic sharp coverage from 0.875 to 0.907; before the history index
change, the 3000 decisions took 23.0 s and the mean append 16.0 ms; 0.22.0 removed the Clef
server, the in-process Laya runtime, the local decision server, the host CLI tier, and the
earlier Ollama decision models.

The measured loop that moves a fork from split to sharp, and the record that a change was kept
or reverted, are in `docs/guide/fork-questions.md`, Measuring a change.

## Known limitations

- `clef-flash` holds 14.2 GB of memory while loaded, and the first decision after the
  keep-alive window pays a load of about 7 s.
- The 0.85 floor rests on 10 split forks and 46 raw answers. A wrong answer above it is
  possible on forks the scenarios do not cover; the safety gates still apply.
- The 6000-character state cap is sized for prose. Token-dense evidence such as hashes or hex
  dumps reached about 4,400 tokens at 5,300 characters, and an earlier 9B decision model took
  14.6 s on it uncached, past the 8000 ms budget; `clef-flash` was not measured on such
  input. A fork that times out falls to the next tier; two in a row pause the Ollama tier for
  30 seconds in every process. Summarize such evidence before it reaches a decision
  context.
- Jev is hosted and opt-in; it can incur a small cost and it receives the redacted decision
  state.
- Cloudflare is hosted and opt-in; it receives the redacted decision state and spends free
  daily Neurons, capped at 9,000 by default.
- `clef-flash` is not fine-tuned on viStack outcomes; its answers are held to the safety
  gates and its own floor.
- Choice quality can degrade with large option sets, so question schemas keep choices small
  and route candidates are prefiltered.
- Confidence is used as a safety threshold, not as proof of correctness.
- The feedback loop proposes changes; it does not train weights or modify workflow files.
