# Phase 5 review packet: sample JSON from the `--json` commands

Made 2026-12-12 from the worktree `/home/claude/wt/f26` (commit `c42f722`, every Phase 5 card), in a scratch folder (`/tmp/p5json`, since deleted; the paths in the answers point there). Each command ran in-process as F-26's tests run them, `main([...,'--json'], ctx_factory=...)`, and each answer is the one JSON line on stdout. Lists are trimmed to their first 3 items ("…N more"), except the nightly's `steps`.

**Exit codes** (`src/portraits/cli/__main__.py`, `schemas/app-calls.json`): 0 ok, 1 error, 2 usage, 75 busy. Every answer has `ok` and `command`; a success adds `result`, a failure adds `error` (`code`, `message`), and a failed `doctor` keeps its `result` beside the error.

**The worlds** (all fixture data, stub or stand-in models, no real network):

- **F-26's world** (`tests/fixtures/f26/f26_helpers.py` over `tests/fixtures/f23/world.py`): the six teachers of `authors_f26.csv`, the hand-made sources, stub models, GitHub and Wikidata replayed, and **the library stand-in (F-05, `tools/library_standin.py`) on loopback**. Used for `sync`, `survey`, `run`, `poll`, `deliver`, `status` and the usage and busy failures. The story: sync, survey, plan, night 1 (9 portraits, 9 packages, which the stand-in takes); the stand-in's admin approves one, sets it as main, turns one down, and sends a `try_again` and a `try_link` with a bad link; `poll`; one day later `run --teachers ernest-holmes --limit 1` (works the `try_again`); `deliver`; `status`.
- **F-28's world** (`tests/fixtures/f28/f28_helpers.py`): `trial` needs F-17's real model client over stand-in model servers, which F-26's stub world doesn't give (in F-26's world `trial` stops on an assertion of the fixture world, an original it doesn't know). Two teachers, cloud off, and a survey report with two curated pairs. `trial` doesn't call the library.
- **F-22's install** (`tests/fixtures/f22/f22_helpers.py`): `doctor` checks an install (folders, database, models, model servers), which F-26's world isn't (there, doctor reports 11 problems that come only from the fixture world). Its requests to the library's host were forwarded to **F-05's stand-in on loopback**, so `network.library` read F-05's outbox; the other network checks read F-22's recordings.

**Secrets:** the fixtures use fake secrets (F-26's and F-22's, built at run time). None of the fake values appears in any command's stdout or stderr, and F-26's own scan (`scan_texts`: every file, row, output and log line of its world) found none; this file was checked for them too. Only secret *names* appear (doctor's `secret.*` checks).

## sync

`portraits sync --json`  
Exit code: **0**

```json
{
  "ok": true,
  "command": "sync",
  "result": {
    "commit": "5f048ec77128ab559d5fb905d36a8a44be34dfed",
    "added": [
      "charles-fillmore",
      "emma-curtis-hopkins",
      "ernest-holmes",
      "…3 more"
    ],
    "renamed": [],
    "updated": [],
    "unchanged": [],
    "left_list": [],
    "row_problems": [],
    "refused_ids": [],
    "slug_clashes": [],
    "eligibility": {
      "charles-fillmore": "qid",
      "emma-curtis-hopkins": "qid",
      "ernest-holmes": "qid",
      "nona-brooks": "qid",
      "malinda-cramer": "qid",
      "annie-rix-militz": "qid"
    },
    "enrich_failures": []
  }
}
```

## survey

`portraits survey --json`  
Exit code: **0**

```json
{
  "ok": true,
  "command": "survey",
  "result": {
    "run_id": 1,
    "sources": [
      "commons",
      "loc",
      "wellcome"
    ],
    "teachers": [
      {
        "teacher_id": "annie-rix-militz",
        "name": "Annie Rix Militz",
        "found": []
      },
      {
        "teacher_id": "charles-fillmore",
        "name": "Charles Fillmore",
        "found": [
          {
            "source": "commons",
            "source_id": "File:F23 cf-p18.png",
            "matched_by": "wikidata_p18",
            "matched_to": "Q9900002601",
            "verdict": "tier1",
            "verdict_reason": "F-23 fixture",
            "licence": "Public domain",
            "licence_tier": 1,
            "width": 450,
            "height": 600,
            "bytes": null
          },
          {
            "source": "loc",
            "source_id": "f23-cf-1920",
            "matched_by": "name_dates",
            "matched_to": "Q9900002601",
            "verdict": "tier1",
            "verdict_reason": "F-23 fixture",
            "licence": "No known restrictions on publication",
            "licence_tier": 1,
            "width": 458,
            "height": 608,
            "bytes": null
          },
          {
            "source": "loc",
            "source_id": "f23-cf-1905",
            "matched_by": "name_dates",
            "matched_to": "Q9900002601",
            "verdict": "tier1",
            "verdict_reason": "F-23 fixture",
            "licence": "No known restrictions on publication",
            "licence_tier": 1,
            "width": 474,
            "height": 624,
            "bytes": null
          },
          "…1 more"
        ]
      },
      {
        "teacher_id": "emma-curtis-hopkins",
        "name": "Emma Curtis Hopkins",
        "found": [
          {
            "source": "commons",
            "source_id": "File:F23 eh-p18.png",
            "matched_by": "wikidata_p18",
            "matched_to": "Q9900002602",
            "verdict": "tier1",
            "verdict_reason": "F-23 fixture",
            "licence": "Public domain",
            "licence_tier": 1,
            "width": 482,
            "height": 632,
            "bytes": null
          },
          {
            "source": "loc",
            "source_id": "f23-eh-1910",
            "matched_by": "name_dates",
            "matched_to": "Q9900002602",
            "verdict": "tier1",
            "verdict_reason": "F-23 fixture",
            "licence": "No known restrictions on publication",
            "licence_tier": 1,
            "width": 490,
            "height": 640,
            "bytes": null
          }
        ]
      },
      "…3 more"
    ],
    "counts": {
      "teachers": 6,
      "teachers_with_candidates": 4,
      "candidates": 11,
      "by_rule": {
        "wikidata_p18": 4,
        "name_dates": 7
      },
      "by_tier": {
        "tier1": 9,
        "tier2": 2,
        "held": 0,
        "refused": 1
      }
    },
    "by_source": {
      "commons": {
        "teachers_with_candidates": 4,
        "candidates": 4,
        "by_rule": {
          "wikidata_p18": 4
        },
        "by_tier": {
          "tier1": 4,
          "tier2": 0,
          "held": 0,
          "refused": 0
        }
      },
      "loc": {
        "teachers_with_candidates": 4,
        "candidates": 5,
        "by_rule": {
          "name_dates": 5
        },
        "by_tier": {
          "tier1": 5,
          "tier2": 0,
          "held": 0,
          "refused": 1
        }
      },
      "wellcome": {
        "teachers_with_candidates": 2,
        "candidates": 2,
        "by_rule": {
          "name_dates": 2
        },
        "by_tier": {
          "tier1": 0,
          "tier2": 2,
          "held": 0,
          "refused": 0
        }
      }
    },
    "no_candidate": [
      "annie-rix-militz",
      "malinda-cramer"
    ],
    "pairs": {
      "charles-fillmore": [
        [
          {
            "source": "commons",
            "source_id": "File:F23 cf-p18.png"
          },
          {
            "source": "loc",
            "source_id": "f23-cf-1920"
          }
        ],
        [
          {
            "source": "commons",
            "source_id": "File:F23 cf-p18.png"
          },
          {
            "source": "loc",
            "source_id": "f23-cf-1905"
          }
        ],
        [
          {
            "source": "commons",
            "source_id": "File:F23 cf-p18.png"
          },
          {
            "source": "wellcome",
            "source_id": "f23w-cf-1935"
          }
        ],
        "…3 more"
      ],
      "emma-curtis-hopkins": [
        [
          {
            "source": "commons",
            "source_id": "File:F23 eh-p18.png"
          },
          {
            "source": "loc",
            "source_id": "f23-eh-1910"
          }
        ]
      ],
      "ernest-holmes": [
        [
          {
            "source": "commons",
            "source_id": "File:F23 eo-p18.png"
          },
          {
            "source": "loc",
            "source_id": "f23-eo-1950"
          }
        ],
        [
          {
            "source": "commons",
            "source_id": "File:F23 eo-p18.png"
          },
          {
            "source": "wellcome",
            "source_id": "f23w-eo-1912"
          }
        ],
        [
          {
            "source": "loc",
            "source_id": "f23-eo-1950"
          },
          {
            "source": "wellcome",
            "source_id": "f23w-eo-1912"
          }
        ]
      ],
      "nona-brooks": [
        [
          {
            "source": "commons",
            "source_id": "File:F23 nb-p18.png"
          },
          {
            "source": "loc",
            "source_id": "f23-nb-copy"
          }
        ]
      ]
    }
  }
}
```

## run

### Plan only (`--dry-run`), before night 1

`portraits run --dry-run --json`  
Exit code: **0**

Nothing is queued yet, so a plain plan is empty; with `--nightly` it adds the teachers due:

```json
{
  "ok": true,
  "command": "run",
  "result": {
    "teachers": [],
    "estimated_cloud_usd": 0.0,
    "estimated_worker_minutes": 0.0
  }
}
```

`portraits run --nightly --dry-run --json`  
Exit code: **0**

```json
{
  "ok": true,
  "command": "run",
  "result": {
    "teachers": [
      "annie-rix-militz",
      "charles-fillmore",
      "emma-curtis-hopkins",
      "…3 more"
    ],
    "estimated_cloud_usd": 0.0,
    "estimated_worker_minutes": 108.0
  }
}
```

### The nightly run (night 1)

`portraits run --nightly --json`  
Exit code: **0**

```json
{
  "ok": true,
  "command": "run",
  "result": {
    "steps": [
      {
        "name": "sync",
        "commit": "5f048ec77128ab559d5fb905d36a8a44be34dfed",
        "added": [],
        "left_list": [],
        "row_problems": 0
      },
      {
        "name": "poll",
        "applied": 0,
        "duplicates": 0,
        "conflicts": 0,
        "invalid": [],
        "cursor": null,
        "error": null,
        "settled": [],
        "requeued": []
      },
      {
        "name": "queue",
        "queued": [
          "annie-rix-militz",
          "charles-fillmore",
          "emma-curtis-hopkins",
          "…3 more"
        ],
        "first_pass_state": "active"
      },
      {
        "name": "run",
        "jobs": 6,
        "stopped_by": null,
        "teachers_done": 6,
        "first_pass_state": "done"
      },
      {
        "name": "deliver",
        "made": [
          "charles-fillmore-1-v1",
          "charles-fillmore-2-v1",
          "charles-fillmore-3-v1",
          "…6 more"
        ],
        "answers": [],
        "skipped": [],
        "failed": [],
        "changed": []
      },
      {
        "name": "backup",
        "copy": "portraits-2026-12-09.db",
        "removed": []
      },
      {
        "name": "rights_log",
        "rows": 12
      }
    ],
    "report": {
      "run_id": 2,
      "started": "2026-12-09T02:00:00.000000Z",
      "ended": "2026-12-09T02:00:02.800000Z",
      "teachers_done": [
        "annie-rix-militz",
        "charles-fillmore",
        "emma-curtis-hopkins",
        "…3 more"
      ],
      "portraits": [
        "charles-fillmore-1",
        "charles-fillmore-2",
        "charles-fillmore-3",
        "…6 more"
      ],
      "spend_usd": {
        "total": 0.0,
        "per_teacher": {}
      },
      "worker_seconds": 0.0,
      "set_aside": [],
      "skipped": [],
      "outbox_applied": [],
      "requests_refused": [],
      "packages": [],
      "paused": [],
      "row_problems": [],
      "suggestions": [],
      "errors": [],
      "stopped_by": null
    }
  }
}
```

### A run for named teachers (the next day)

`portraits run --teachers ernest-holmes --limit 1 --json`  
Exit code: **0**

```json
{
  "ok": true,
  "command": "run",
  "result": {
    "run_id": 3,
    "started": "2026-12-10T02:00:02.800000Z",
    "ended": "2026-12-10T02:00:02.800000Z",
    "teachers_done": [
      "ernest-holmes"
    ],
    "portraits": [
      "ernest-holmes-4"
    ],
    "spend_usd": {
      "total": 0.0,
      "per_teacher": {}
    },
    "worker_seconds": 0.0,
    "set_aside": [],
    "skipped": [],
    "outbox_applied": [],
    "requests_refused": [],
    "packages": [],
    "paused": [],
    "row_problems": [],
    "suggestions": [],
    "errors": [],
    "stopped_by": null
  }
}
```

## trial

`portraits trial --json`  
Exit code: **0**

The full answer carries the paths of the trial's two files; the app reads them for the board. `result.json`'s keys: `contenders`, `engraving`, `items`, `kind`, `pip20`, `recipe_version`, `spend_usd`, `stopped_by`, `trial_run_id`, `winner`, `worker_seconds`. `board.json`'s keys: `contenders`, `kind`, `page_rgb`, `rows`, `stopped_by`, `trial_run_id`, `winner`.

```json
{
  "ok": true,
  "command": "trial",
  "result": {
    "trial_run_id": "trial-20261209T020000Z-1",
    "kind": "trial",
    "stopped_by": null,
    "result_json": "<scratch>",
    "board_json": "<scratch>"
  }
}
```

### trial before any survey (exit 1)

`portraits trial --json`  
Exit code: **1**

```json
{
  "ok": false,
  "command": "trial",
  "error": {
    "code": "no_survey",
    "message": "no survey report yet: run `portraits survey` first"
  }
}
```

### trial with flags that can't go together (exit 2)

`portraits trial --examples --side-by-side --json`  
Exit code: **2**

```json
{
  "ok": false,
  "command": "trial",
  "error": {
    "code": "usage",
    "message": "--side-by-side and --examples can't be used together"
  }
}
```

## deliver

`portraits deliver --json`  
Exit code: **0**

After the `try_again` run: the remake's package and the answers to the two library requests.

```json
{
  "ok": true,
  "command": "deliver",
  "result": {
    "made": [
      "ernest-holmes-4-v1"
    ],
    "answers": [
      "standin-000005",
      "standin-000004"
    ],
    "skipped": [],
    "failed": [],
    "changed": []
  }
}
```

## poll

`portraits poll --json`  
Exit code: **0**

The five items the stand-in's admin added after night 1.

```json
{
  "ok": true,
  "command": "poll",
  "result": {
    "applied": 5,
    "duplicates": 0,
    "conflicts": 0,
    "invalid": [],
    "cursor": "000005",
    "error": null,
    "settled": [
      {
        "item_id": "standin-000001",
        "kind": "approve",
        "outcome": "applied"
      },
      {
        "item_id": "standin-000002",
        "kind": "set_main",
        "outcome": "applied"
      },
      {
        "item_id": "standin-000003",
        "kind": "turn_down",
        "outcome": "applied"
      },
      "…2 more"
    ]
  }
}
```

## status

`portraits status --json`  
Exit code: **0**

```json
{
  "ok": true,
  "command": "status",
  "result": {
    "running": null,
    "last_run": {
      "run_id": 3,
      "started": "2026-12-10T02:00:02.800000Z",
      "ended": "2026-12-10T02:00:02.800000Z",
      "stopped_by": null,
      "summary": {
        "teachers_done": 1,
        "portraits": 1,
        "set_aside": 0,
        "skipped": 0,
        "packages": 0,
        "errors": 0,
        "spend_usd": 0.0
      }
    },
    "cloud": {
      "enabled": false
    },
    "spend": {
      "tonight": {
        "usd": 0.0,
        "cap_usd": 10.0
      },
      "month": {
        "usd": 0.0,
        "cap_usd": 30.0
      },
      "first_pass": {
        "usd": 0.0,
        "cap_usd": 100.0,
        "state": "done"
      }
    },
    "worker_card": {
      "tonight_minutes": 0.0,
      "budget_minutes": 240.0
    },
    "packages": {
      "made": 10,
      "answers": 2,
      "not_shipped": 10
    },
    "versions": {
      "recipe": "0.5.0",
      "code": "0.1.0"
    },
    "waiting": {
      "teachers_to_identify": [],
      "held_originals": [],
      "row_problems": [],
      "stuck_jobs": [],
      "outbox": [],
      "refused_requests": [
        {
          "item_id": "standin-000005",
          "kind": "try_link",
          "refused_reason": "bad_link"
        }
      ],
      "failed_portraits": [],
      "packages_not_made": [],
      "board": null
    }
  }
}
```

## doctor

### A healthy install

`portraits doctor --json`  
Exit code: **0**

```json
{
  "ok": true,
  "command": "doctor",
  "result": {
    "status": "ok",
    "checks": [
      {
        "name": "settings",
        "ok": true,
        "detail": "the settings loaded (recipe 0.5.0); every endpoint setting passes"
      },
      {
        "name": "secrets_file",
        "ok": true,
        "detail": "the secrets file <scratch> reads, mode 600"
      },
      {
        "name": "secret.GITHUB_TOKEN",
        "ok": true,
        "detail": "GITHUB_TOKEN is present"
      },
      "…14 more"
    ],
    "failed": [],
    "version": "0.1.0",
    "commit": "c42f722122bb76f80280f176ac79b968ca7f6abb"
  }
}
```

### With `--network`

`portraits doctor --network --json`  
Exit code: **0**

The network checks come after the local ones; trimmed here, so they are: `network.wikidata` ok=True: https://www.wikidata.org answers; `network.commons` ok=True: https://commons.wikimedia.org answers; `network.loc` ok=True: https://www.loc.gov answers; `network.wellcome` ok=True: https://api.wellcomecollection.org answers; `network.github` ok=True: GitHub answers with the teacher list; `network.library` ok=True: the library's outbox at https://library.f22.test answers.

```json
{
  "ok": true,
  "command": "doctor",
  "result": {
    "status": "ok",
    "checks": [
      {
        "name": "settings",
        "ok": true,
        "detail": "the settings loaded (recipe 0.5.0); every endpoint setting passes"
      },
      {
        "name": "secrets_file",
        "ok": true,
        "detail": "the secrets file <scratch> reads, mode 600"
      },
      {
        "name": "secret.GITHUB_TOKEN",
        "ok": true,
        "detail": "GITHUB_TOKEN is present"
      },
      "…20 more"
    ],
    "failed": [],
    "version": "0.1.0",
    "commit": "c42f722122bb76f80280f176ac79b968ca7f6abb"
  }
}
```

### Doctor failing (exit 1, its result in the envelope)

`portraits doctor --json`  
Exit code: **1**

The same install with `LIBRARY_PORTRAITS_KEY` left out of the secrets file and a local model server that serves another model.

```json
{
  "ok": false,
  "command": "doctor",
  "error": {
    "code": "failed",
    "message": "doctor found 2 problem(s) (portraits 0.1.0): secret.LIBRARY_PORTRAITS_KEY: LIBRARY_PORTRAITS_KEY is missing from the secrets file; local_model_server: the local model server at http://127.0.0.1:38105/v1 doesn't serve qwen3.8-27b (it serves: some-other-model)"
  },
  "result": {
    "status": "failed",
    "checks": [
      {
        "name": "settings",
        "ok": true,
        "detail": "the settings loaded (recipe 0.5.0); every endpoint setting passes"
      },
      {
        "name": "secrets_file",
        "ok": true,
        "detail": "the secrets file <scratch> reads, mode 600"
      },
      {
        "name": "secret.GITHUB_TOKEN",
        "ok": true,
        "detail": "GITHUB_TOKEN is present"
      },
      "…14 more"
    ],
    "failed": [
      "secret.LIBRARY_PORTRAITS_KEY",
      "local_model_server"
    ],
    "version": "0.1.0",
    "commit": "c42f722122bb76f80280f176ac79b968ca7f6abb"
  }
}
```

## Failures

### Usage error (exit 2)

`portraits run --limit 0 --json`  
Exit code: **2**

```json
{
  "ok": false,
  "command": "run",
  "error": {
    "code": "usage",
    "message": "portraits run: argument --limit: must be 1 or more"
  }
}
```

`portraits run --teachers no-such-teacher --json`  
Exit code: **2**

An unknown teacher is also a usage error (exit 2), with its own code:

```json
{
  "ok": false,
  "command": "run",
  "error": {
    "code": "unknown_teacher",
    "message": "no such teacher: no-such-teacher"
  }
}
```

### Busy (exit 75)

`portraits run --json`  
Exit code: **75**

A second `run` while the run's lock (`run.lock` in the work folder, `flock`) is held, here by `run_lock(ctx)` in the same process, as a running run holds it.

```json
{
  "ok": false,
  "command": "run",
  "error": {
    "code": "busy",
    "message": "another portraits run is running; try later"
  }
}
```
