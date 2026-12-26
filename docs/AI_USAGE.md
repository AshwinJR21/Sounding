# How AI was used

## What AI wrote

Claude Code (model Claude Sonnet 5.6) wrote all the code, configuration, tests, sample scripts, the
measurement script and the documentation in this repository, working from written build instructions that
Ashwin provided. It made one commit per task, plus two small fixes found during the final checks, in one session on 26 December 2026.
Claude Code (model Claude Opus 5.6) later redesigned the page at Ashwin's request, and wrote `SCALING.md` and `VIDEO_SCRIPT.md`.

## How it was checked

The checks were run by the same agent against the running system.

| Check | How |
|---|---|
| Rules and states | `api/tests/test_rules.py`, with made-up times |
| Login, roles, errors, `/live` | `api/tests/test_api.py` against the running API, also through nginx |
| Bad readings | `samples/send_readings.sh`, confirming each sample raises the rejected count by one |
| Database outage | Stopped `db` for 20 s and confirmed there is no gap in the stored `seq` |
| Restarts | Restarted `api`, `db` and `broker` one at a time, sampling the states (`docs/results/restarts.txt`) |
| Fresh clone | Started a clone in a separate folder with one `docker compose up` |
| Simulator repeatability | Compared the first 60 values of each sensor across two runs |
| The page | Driven in headless Microsoft Edge (Playwright): every fault, a 30 s link drop, the viewer's screen and the disconnected screen |
| Timings in the README | `scripts/measure.py`; raw output is in `docs/results/` |

Not checked by the agent: running with Wi-Fi off, and a person reading the code. Both are still to do.

## Copied code

No code was copied from a named source. The libraries used are pinned in `api/requirements.txt`,
`simulator/requirements.txt` and `web/package.json`.
