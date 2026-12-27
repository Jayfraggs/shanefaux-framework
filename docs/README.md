# Documentation

Welcome to the **Claim Detective** (`shanefaux-framework`) documentation. Every guide here reflects the actual CLI flags, JSON contracts, tests, and workflows in this repository.

## Start here

| Guide | What it covers |
| --- | --- |
| [Getting Started](getting-started.md) | Installing core, dev, system, and optional AI dependencies; running your first measurement and evidence card. |
| [Architecture](architecture.md) | System layers, offline/deterministic contract, data flow, module boundaries, and Mermaid diagrams. |
| [Result Schema & Exit Codes](result-schema.md) | Shared `schema: 1` JSON contract, exact verdict decision table, and CLI exit codes (`0`, `1`, `2`). |
| [Honesty, Safety & Privacy](honesty-and-safety.md) | Public-claim rules, GPS/serial redaction, confirmation gate, blind measuring, hazard refusals, and limits. |

## Core features

| Feature | Script(s) | Guide |
| --- | --- | --- |
| Measurement (`grid`, `plane`, `depth`, `fall`) | [`measure.py`](../claim-detective/scripts/measure.py) | [Measurement](features/measurement.md) |
| Perspective correction (`homography`) | [`rectify.py`](../claim-detective/scripts/rectify.py) | [Perspective Correction](features/perspective.md) |
| Video timing & tracking | [`video.py`](../claim-detective/scripts/video.py) | [Video Toolkit](features/video.md) |
| File metadata forensics | [`forensics.py`](../claim-detective/scripts/forensics.py) | [Metadata Forensics](features/forensics.md) |
| Physics verification | [`physics.py`](../claim-detective/scripts/physics.py) | [Physics Verification](features/physics.md) |
| Optional auto-detection | [`detect.py`](../claim-detective/scripts/detect.py), [`setup_models.py`](../claim-detective/scripts/setup_models.py) | [Auto-Detection](features/auto-detection.md) |
| Evidence card rendering | [`card.py`](../claim-detective/scripts/card.py) | [Evidence Card](features/evidence-card.md) |
| Release packaging | [`build_release.py`](../claim-detective/scripts/build_release.py) | [Release Packaging](features/release-packaging.md) |

## Investigator mode features

All modules live under [`claim-detective/scripts/investigate/`](../claim-detective/scripts/investigate/).

| Feature | Module(s) | Guide |
| --- | --- | --- |
| Pipeline orchestrator | [`run.py`](../claim-detective/scripts/investigate/run.py) | [Orchestrator](features/orchestrator.md) |
| Blind measuring & leak checks | [`blind.py`](../claim-detective/scripts/investigate/blind.py), [`blind_check.py`](../claim-detective/scripts/investigate/blind_check.py) | [Blind Measuring](features/blind-measuring.md) |
| Error budget & visibility checklist | [`budget.py`](../claim-detective/scripts/investigate/budget.py), [`checklist.py`](../claim-detective/scripts/investigate/checklist.py) | [Error Budget & Checklist](features/error-budget.md) |
| Sensitivity & flip-point analysis | [`suspects.py`](../claim-detective/scripts/investigate/suspects.py) | [Sensitivity & Flip Points](features/sensitivity-and-flip-points.md) |
| Independent witnesses & conflicts | [`witnesses.py`](../claim-detective/scripts/investigate/witnesses.py) | [Witnesses](features/witnesses.md) |
| Theory board & rival tests | [`theories.py`](../claim-detective/scripts/investigate/theories.py), [`theory_tests.py`](../claim-detective/scripts/investigate/theory_tests.py) | [Theories & Diagnostic Tests](features/theories-and-tests.md) |
| Optical & motion physics clues | [`clues.py`](../claim-detective/scripts/investigate/clues.py) | [Physics Clues](features/physics-clues.md) |
| Safe home experiments | [`experiment.py`](../claim-detective/scripts/investigate/experiment.py) | [Experiments](features/experiments.md) |
| Case reports & video scripts | [`report.py`](../claim-detective/scripts/investigate/report.py) | [Case Reports & Scripts](features/case-reports-and-scripts.md) |

## Operations & reference

| Guide | What it covers |
| --- | --- |
| [Benchmarking & Accuracy](benchmarking.md) | Synthetic pinhole cases, baseline metrics, regression gates, and private real-photo bench setup. |
| [Testing & CI](testing-and-ci.md) | Test layout, markers, `--disable-socket`, ruff, GitHub Actions workflows, Dependabot, and branch protection. |
| [Reference Data](references.md) | Contents and purpose of the 6 files in `claim-detective/references/`. |
| [Troubleshooting & Known Limits](troubleshooting.md) | Common exit-2 errors, geometry refusals, tool caveats, and unverified areas. |
| Agent skill instructions | [`claim-detective/SKILL.md`](../claim-detective/SKILL.md) |

> Implementation prompt packs from development are archived on the [`Dev`](https://github.com/Jayfraggs/shanefaux-framework/tree/Dev/docs/prompts/packs) branch, not on `main`.
