# PAKAD

**Answer quality, cost and drift as first-class SLOs for an LLM application.**

Track 4, Observability Hackathon 2026. Built on Grafana, Prometheus, Loki, Tempo
and OpenTelemetry.

> **Read `PORTING.md` first.** The organisers require the dashboard to be built
> inside the repository they share on the day, and a separate repository means
> disqualification. This kit is meant to be copied into their repo within the
> first fifteen minutes, not submitted as its own.

---

## Before the day

Three things, in order, because the build window is two and a half hours.

**Pre-pull the images.** Grafana, Prometheus, Loki, Tempo and Alloy together are
around 1.5 GB. On venue wifi that is the difference between starting at 1:00 PM
and starting at 1:40 PM.

```bash
docker compose pull
```

**Pre-build the app image.**

```bash
docker compose build
```

**Read `PORTING.md` once.** It covers the three shapes the official repository
can arrive in, and what to copy in each case.

---

## What this is

A small railway helpdesk assistant that answers only from a local set of policy
documents, plus the observability layer that watches it.

Every request produces one OpenTelemetry trace. Inside that trace sit the
guardrail check, the retrieved evidence, the model call with `gen_ai.*`
attributes, and a verdict: a groundedness score, the token count, the rupee cost
and any safety flags.

Traces go to Tempo, metrics to Prometheus, redacted logs to Loki. Grafana sits on
top with four dashboards and four alert rules that fire on quality, not uptime.

The point is simple. A wrong answer from an LLM looks exactly like a right one:
HTTP 200, low latency, no exception. Standard dashboards stay green. PAKAD makes
that failure a number you can alert on.

---

## Run it

```bash
cp .env.example .env
# paste your NVIDIA key into .env -> NVIDIA_API_KEY=nvapi-...
docker compose up -d --build
```

Then:

| What | Where |
| --- | --- |
| Demo page | open `web/index.html` in a browser |
| API | http://localhost:8000/health |
| Grafana | http://localhost:3000 (anonymous admin, no login) |
| Prometheus | http://localhost:9090 |
| Loki | http://localhost:3100 |
| Tempo | http://localhost:3200 |

First boot takes about 90 seconds because Grafana and Tempo need to come up
before the dashboards appear. If the PAKAD folder is empty, wait and refresh.

**No key?** Set `LLM_PROVIDER=mock` in `.env`. Everything still works: mock
answers are deterministic, one in seven of them carries a fabricated figure, so
the quality panel has something real to catch.

---

## Provider switch

| `LLM_PROVIDER` | What it calls |
| --- | --- |
| `nvidia` (default) | NVIDIA NIM, OpenAI-compatible, `https://integrate.api.nvidia.com/v1` |
| `openai` | OpenAI chat completions |
| `ollama` | a local Ollama server |
| `mock` | nothing, deterministic offline answers |

`nvidia`, `openai` and `ollama` share one code path because they all speak the
same chat-completions shape. Changing provider is one environment variable, no
code change.

Default model is `meta/llama-3.1-8b-instruct`. Any NIM model id works, for
example `nvidia/llama-3.3-nemotron-super-49b-v1`.

---

## The four dashboards

**PAKAD · SLO overview.** Throughput, p50/p95/p99 latency against the 2500 ms
line, success ratio, groundedness quantiles, breach rate, fallbacks, and a live
table of the slowest traces.

**PAKAD · Cost and tokens.** Cost per answer in dollars and rupees against the
0.0035 USD ceiling, spend rate by model, tokens split into prompt and
completion, spend by tenant, and the context size handed to the model. Long
context is usually why a route gets expensive.

**PAKAD · Quality and drift.** Groundedness p50 and p10, breach ratio,
unsupported answers by severity, retrieval score next to judge cost, the log
lines for answers that missed the SLO, and traces filtered by the attribute the
judge wrote onto the span.

**PAKAD · Security and guardrails.** Injection attempts per minute, PII
redactions by kind, the blocked request log, and the traces that hit the
guardrail.

Every log line carries `trace_id`. Clicking it in Loki opens the trace in Tempo,
and Tempo links back to the same window in Loki. That round trip is the whole
point: an alert lands on the answer that broke, not on a graph.

---

## The four alerts

Provisioned in `grafana/provisioning/alerting/rules.yml`.

| Fires when | What happens | Owner |
| --- | --- | --- |
| More than 2 percent of answers below the groundedness SLO in 5 min | Page on-call, runbook points at the Quality dashboard | AI on-call |
| Cost per answer above 35 paise (0.004 USD) for 30 min | Notify the product owner | Product owner |
| Groundedness drops more than 0.15 right after a version change | Block the rollout, restore the previous version | Release gate |
| Fallback rate above 0.05 per second | Check the provider, flip to mock if it is down | AI on-call |
| More than 20 injection attempts per minute | Open a security ticket with samples from Loki | Security |

Each rule carries `__dashboardUid__` so the alert opens the right board, and a
`trace_link` annotation that opens Tempo filtered to the service and the last
fifteen minutes.

---

## Prove it

```bash
bash scripts/prove.sh
```

The script sends 200 questions from the fixed seed set, records the baseline,
rolls a deliberately weaker model version, then polls the Grafana alerting API
until the regression rule fires and prints how many seconds it took. That number
is the mean time to detect, measured rather than claimed.

---

## Three minute demo

```bash
make up          # first time only
make demo
```

The script warms the app up, asks one question and prints the verdict, injects a
provider timeout so the fallback counter moves, then rolls a weaker model version
and shows groundedness fall on the Quality dashboard.

Manual version:

```bash
curl -X POST localhost:8000/chat -H 'content-type: application/json' \
  -d '{"question":"What is the tatkal charge for sleeper class?","tenant":"web","route":"policy"}'
```

```bash
curl -X POST localhost:8000/admin/model-version -H 'content-type: application/json' -d '{"version":"2.0.0-weak"}'
curl -X POST localhost:8000/admin/failure -H 'content-type: application/json' -d '{"mode":"timeout"}'
curl -X POST localhost:8000/admin/failure -H 'content-type: application/json' -d '{"mode":"none"}'
```

---

## How the judge works

`app/quality.py`. No second model call, no GPU, no queue.

It takes the answer, strips stopwords, and measures how much of the answer's
vocabulary actually appears in the evidence that was handed to the model. Then it
does the same for numbers, and penalises any figure that is not in the evidence,
because an invented fee or date is the cheapest lie to catch.

Result is a score from 0 to 1, a severity band, and the list of unsupported
terms. It runs in single digit milliseconds, which is why it can sit on the
response path instead of in a nightly job.

Honest limits: it is a lexical judge, not a semantic one. It will miss a
paraphrase that says the wrong thing in the right words. That is why the score is
one signal among several, and why the trace still carries the raw evidence for a
human to check.

---

## Layout

```
app/
  main.py          request path: guardrail, retrieve, generate, judge, record
  llm.py           nvidia, openai, ollama, mock behind one function
  rag.py           TF-IDF retrieval over docs/, no vector database
  quality.py       groundedness scorer and cost arithmetic
  guardrails.py    injection patterns and PII redaction
  metrics.py       every Prometheus instrument, named once
  telemetry.py     OTLP to Tempo
  logging_setup.py JSON logs with trace id on every line
docs/              the policy corpus the assistant is allowed to use
prometheus/        scrape config and recording rules
loki/              single binary, filesystem storage, 24h retention
tempo/             OTLP receiver, local blocks
alloy/             tails the log file and pushes to Loki
grafana/           datasources, four dashboards, four alert rules
web/index.html     demo page, no build step
loadgen/load.py    traffic generator
scripts/demo.sh    the three minute demo
```

---

## Metrics

| Metric | Type | Labels |
| --- | --- | --- |
| `llm_requests_total` | counter | provider, model, status, route |
| `llm_request_duration_seconds` | histogram | provider, model |
| `llm_tokens_total` | counter | provider, model, kind |
| `llm_cost_usd_total` | counter | provider, model, tenant |
| `llm_groundedness_score` | histogram | model |
| `llm_quality_slo_breach_total` | counter | model |
| `llm_hallucination_total` | counter | model, severity |
| `llm_prompt_injection_total` | counter | action |
| `llm_pii_redactions_total` | counter | kind |
| `llm_fallback_total` | counter | reason |
| `llm_retrieval_score` | histogram | model |
| `llm_judge_duration_seconds` | histogram | model |
| `llm_context_chars` | histogram | model |
| `llm_active_requests` | gauge | none |
| `llm_model_version_info` | gauge | model, version |

---

## Troubleshooting

**Dashboards are empty.** No traffic yet. Run `python3 loadgen/load.py --n 40`.

**`no_api_key` in the fallback counter.** `.env` has a placeholder key. Paste the
real one and `docker compose up -d app`.

**401 from NVIDIA.** The key is wrong or expired. Check with
`curl -H "Authorization: Bearer $NVIDIA_API_KEY" https://integrate.api.nvidia.com/v1/models`.

**Grafana has no PAKAD folder.** The provisioning mount is wrong, or Grafana
started before the dashboards existed. `docker compose restart grafana`.

**Logs missing in Loki.** Alloy reads `./logs/app.jsonl`. Check the app container
can write there: `docker compose exec app ls -l /var/log/app`.

---

## Guardrails on the telemetry itself

Three knobs exist because an observability layer can become its own outage.

`TENANT_ALLOWLIST` (default `web,app,kiosk,public,red-team`). Any tenant outside
the list collapses into `other`, so a client cannot create unlimited label values
and blow up Prometheus cardinality.

`LOG_PAYLOAD_SAMPLE_RATE` (default `0.1`). Every request is traced and counted,
but the full question and answer are written to Loki for a tenth of them. The
rest keep a 60 character preview. Metrics stay complete, payload storage does not.

`JUDGE_ESCALATE` (default `false`). When on, an answer that fails the
deterministic judge is sent back to the model for a one word second opinion. It
is off by default so a demo costs nothing extra, and it only ever runs on the
flagged minority.

---

## Cost numbers

NVIDIA credits are free, so the cost panel would show zero and prove nothing.
`PRICE_IN_PER_1M` and `PRICE_OUT_PER_1M` are therefore a nominal table you can
set to whatever your real provider charges. Defaults are 1.5 and 6.0 dollars per
million tokens, which puts a typical answer near 0.003 USD. These are
placeholders, not a quote.

---

## How this maps to the judging criteria

The organisers score five things. Here is where each one is answered.

| Criterion | Where it shows |
| --- | --- |
| Problem understanding | The Quality board: a wrong answer looks like a right one, so quality becomes the metric, not latency |
| Technical implementation | `app/main.py` request path, one trace per answer, deterministic judge in single digit milliseconds |
| Observability approach | Metrics, logs and traces all present, correlated in both directions between Loki and Tempo, five alert rules |
| Practical impact | Cost attributed per tenant and route, regressions caught after a version change, fallbacks visible when the provider fails |
| Demonstration | `make demo` runs the whole story in three minutes, `scripts/prove.sh` measures detection time instead of claiming it |

No slide deck is needed on the day. The dashboard is the argument.

---

## Disclosure

Built for the Observability Hackathon with AI assistance for scaffolding and
copy, reviewed and tested by the team. All failure injection runs against our own
service. No third party system is touched. No production data is used: the corpus
is written by us, and PII is redacted before anything is logged.
#   P a k a d  
 