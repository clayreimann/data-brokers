# data-brokers

Runs [fuck_data_brokers](https://github.com/gary23w/f-ck_data_brokers) for several people from one small container: it writes and optionally sends deletion requests once a day, shows what needs a human, and exports Prometheus metrics. All the real work (the broker list, the letters, the legal deadlines, reading replies) is upstream's, by gary23w and contributors; this project pins it and schedules it.

**Each person must agree, and must send from their own mailbox.** The letters say "This is my own request".

## Quick start, two people

```sh
cp config/people.example.toml config/people.toml   # rename alice and bob
cp .env.example .env && chmod 600 .env             # one app password each
mkdir -p data metrics && sudo chown 1001:1001 data metrics
docker compose up -d --build
docker exec -it data-brokers databrokers exec alice setup
docker exec -it data-brokers databrokers run alice
docker exec data-brokers databrokers status
```

Repeat `setup` and `run` for bob. Nothing is sent yet. The status page is on <http://127.0.0.1:8080>; each person has a page of ready-made letters and one of forms to fill in.

The web pages have **no authentication** and hold personal details. Publish them only behind forward-auth.

## Turning on sending

1. Put the person's app password in `.env` as `SMTP_PASS_<NAME>`.
2. `docker exec -it data-brokers databrokers exec alice send --limit 1`. This shows upstream's warning and, if answered yes, sends one letter. Until then only follow-ups go out.
3. Set `send = true` for them in `people.toml` (and `inbox = true` to have replies read over IMAP), then `docker compose up -d --force-recreate`.

For a provider the engine does not know, run `exec <name> setup --mail smtp` first. Outlook.com, Hotmail and Live do not accept app passwords, so send theirs by hand from the letters page.

## Pace

`per_day` (default 25, minimum 20, which is the engine's own floor) caps new letters. In a simulated California run of the pinned list: 699 email brokers, first pass in 28 days, then one reminder about 45 days later to each broker that stayed silent. Reminders and answers to replies are not capped. Your provider's limits still apply.

About 40 more brokers take only a web form, which you fill in yourself and record with `exec <name> sent REF`.

Upstream sends a new first letter after 180 days, only to brokers that said they deleted your data or had none. Silent brokers and the others are not asked again.

## Commands

| `databrokers …` | |
|---|---|
| `serve` | the default: schedule, metrics, web page |
| `run [name]` | run now; counts as today's run |
| `exec <name> …` | any upstream command for one person: `setup`, `sent`, `reply`, `inbox`, `chase`, `status` |
| `status` | one line per person |

Restart the container after editing `people.toml` or `.env`. `TZ` sets the time zone for `run_at`. A day missed while stopped is made up at start; the schedule never runs twice on one day. `run` by hand can, and sends another batch.

## Metrics

Set `METRICS_FILE` (node_exporter textfile collector) or `WEB_PORT` (`/metrics`). Alert rules are in `prometheus/alerts.yml`.

| Metric | Labels |
|---|---|
| `databrokers_build_info` | `engine_version` |
| `databrokers_brokers_eligible`, `databrokers_brokers_contacted` | `person` |
| `databrokers_requests` | `person`, `state` |
| `databrokers_letters_waiting` | `person` |
| `databrokers_last_run_timestamp_seconds`, `databrokers_last_success_timestamp_seconds` | `person` |
| `databrokers_last_run_sent` | `person` |
| `databrokers_action_required` | `person`, `kind` |

`kind` is `setup`, `consent`, `credentials`, `mail_error`, `forms`, `replies`, `complaints` or `send_page`; 0 means clear. `replies` clears when you run `exec <name> inbox`.

## Updating the engine

It is pinned by version and hash in `requirements.txt`. Dependabot proposes updates a week after release; read upstream's changes before merging, since it handles mailbox passwords. By hand: change the version and both hashes (from `https://pypi.org/pypi/fuck-data-brokers/<version>/json`), then `docker build --target upstream-test .` and `docker build --target test .`.

Back up `data/`: it is the only record of what was sent.

## License

MIT for this repository. Upstream is MIT licensed, copyright its authors.
