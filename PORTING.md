# Porting this into the official repository

Read this before 12:00 PM on hackathon day.

The shortlist instructions are explicit: all teams must build their Grafana
dashboard **exclusively in the repository the organisers share on the day**, and
using a separate repository is an immediate disqualification. This zip is
therefore a kit, not a submission. It moves into their repo, not instead of it.

---

## Step 1: open the official repo first

At 12:00 PM the organisers share the challenge and the repository link. Clone it
before you touch anything else.

```bash
git clone <official-repo-url> official
cd official
```

Then look at what is already there. That decides which of the three cases below
you are in.

---

## Case A: the repo is empty or nearly empty

Copy the whole kit in, keeping the folder names.

```bash
cp -r /path/to/pakad/app        .
cp -r /path/to/pakad/docs       .
cp -r /path/to/pakad/prometheus .
cp -r /path/to/pakad/loki       .
cp -r /path/to/pakad/tempo      .
cp -r /path/to/pakad/alloy      .
cp -r /path/to/pakad/grafana    .
cp -r /path/to/pakad/web        .
cp    /path/to/pakad/docker-compose.yml .
cp    /path/to/pakad/Dockerfile .
cp    /path/to/pakad/requirements.txt .
cp    /path/to/pakad/.env.example .
cp .env.example .env            # then paste the API key
docker compose up -d --build
```

That is the fast path, roughly ten minutes including the image pull if you
pre-pulled the night before.

## Case B: the repo already has a docker compose stack

Do not fight it. Keep their stack, add our service.

1. Copy `app/` and `docs/` into the repo.
2. Add a service block to **their** compose file, modelled on ours, pointing at
   **their** Grafana, Prometheus, Loki and Tempo service names.
3. If their Prometheus scrapes by service discovery, add a scrape target for
   `app:8000` and drop in `prometheus/rules.yml` under `rule_files`.
4. If their stack has no Loki or Tempo, add the two services from our compose
   file. Both are single container with a config file.

The only thing our app needs is an OTLP HTTP endpoint and a Prometheus scrape.

## Case C: the repo has a Grafana provisioning folder already

Copy our dashboards in and leave their datasources alone, unless their datasource
UIDs differ.

```bash
cp grafana/dashboards/*.json  <their>/provisioning/dashboards/
```

If their datasource UIDs are not `prometheus`, `loki` and `tempo`, do a find and
replace across the four dashboard JSON files. It is a single string each.

---

## Step 2: get the dashboards visible fast

If provisioning works, they appear under the **PAKAD** folder on their own.

If it does not, or you are short on time, import by hand. It takes two minutes
per board and always works:

1. Grafana, left menu, Dashboards, New, Import.
2. Paste the contents of one file from `grafana/dashboards/`.
3. Pick the Prometheus datasource when asked, then Import.
4. Repeat for the other three.

Do this before you start debugging provisioning. A visible dashboard scores.
A perfect provisioning setup that shows nothing does not.

---

## Step 3: prove it is live

```bash
curl localhost:8000/health
python3 loadgen/load.py --n 60 --concurrency 4
```

Then open the SLO board. If the panels move, you are done and you can spend the
rest of the build window on polish.

---

## If the challenge is not Observability for AI

The organisers release one of four themes on the day. If you get a different one,
`app/` is the only part that does not carry over. Everything else does:

| Part | Reusable for any track |
| --- | --- |
| `prometheus/`, `loki/`, `tempo/`, `alloy/`, `grafana/provisioning/` | Yes, unchanged |
| `grafana/dashboards/` | The panel patterns, metric names change |
| `app/metrics.py` | Yes, it is just instrument definitions |
| `app/main.py` | The request path shape, the domain logic changes |
| `app/rag.py`, `app/quality.py`, `app/guardrails.py` | Only for the AI track |

If the theme changes, keep the stack, rewrite the app, and rename the metrics.
The judge is scoring observability, not the domain.
