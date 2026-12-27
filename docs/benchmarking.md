# Benchmarking & Accuracy

Claim Detective ships a reproducible synthetic benchmark suite and a template workflow for evaluating consented real photos stored in a private repository.

## Synthetic benchmark suite

- **Generator:** [`claim-detective/scripts/make_synthetic.py`](../claim-detective/scripts/make_synthetic.py) creates seeded pinhole-projection scenes (`f=1000 px`, `cx=500 px`, `cam_h=1.5 m`, `horizon=400 px`) with Gaussian pixel noise, `cant-tell` wide-uncertainty cases, and adversarial ±40 px `bad-horizon` cases.
- **Cases:** [`claim-detective/bench/cases/`](../claim-detective/bench/cases/) contains 53 synthetic JSON cases (48 depth + 5 physics). See [`claim-detective/bench/README.md`](../claim-detective/bench/README.md) for adding cases.
- **Runner:** [`claim-detective/scripts/bench.py`](../claim-detective/scripts/bench.py) supports `plane`, `depth`, `fall`, `homography`, `projectile`, `collision`, and `buoyancy`.

### Saved baseline

Baseline result: [`20261226T170413_192652Z.json`](../claim-detective/bench/results/20261226T170413_192652Z.json) (48 depth cases from `make_synthetic.py --seed 1 --n 40`):

| Subset | n | Median Abs % Error | Worst Abs % Error | 95% Coverage | Verdict Accuracy | False-Confident |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Nominal (`level` / `noisy`, 3 px) | 40 | 0.81% | 7.19% | 100.0% | 100.0% | 0 |
| `cant-tell` (wide uncertainty) | 8 | 2.48% | 7.19% | 100.0% | 100.0% | 0 |
| Adversarial (`bad-horizon`, ±40 px) | 8 | 10.66% | 25.75% | 0.0% | 0.0% | 8 |

> The `bad-horizon` slice intentionally offsets the horizon by ±40 px to demonstrate why an unverified horizon creates biased, false-confident verdicts.

## CLI usage

```bash
# Generate synthetic cases
python3 claim-detective/scripts/make_synthetic.py --seed 1 --n 40 --noise 3.0 --out-dir /tmp/cases --json

# Run benchmark (writes timestamped JSON under --results-dir)
python3 claim-detective/scripts/bench.py run \
  --cases-dir claim-detective/bench/cases \
  --results-dir /tmp/bench-results

# Filter by tag
python3 claim-detective/scripts/bench.py run --tag level --results-dir /tmp/bench-results

# Regression comparison (exits 1 if false-confident rises or median error worsens > 0.5 pp)
python3 claim-detective/scripts/bench.py compare OLD.json NEW.json

# Aggregate-only Markdown table (no case IDs, filenames, paths, or per-case values)
python3 claim-detective/scripts/bench.py summary NEW.json --label "Run totals"
```

## Regression thresholds

`bench.py compare` exits `1` (`REGRESSION`) if any of the following hold:
- `false_confident` increased (`delta > 0`).
- `median_abs_pct_error` worsened by more than `0.5` percentage points.
- The previous run produced a valid median error and the new run produced none.

## CI workflows

- **Public PR benchmark:** [`.github/workflows/bench.yml`](../.github/workflows/bench.yml) runs base and PR `measure.py` against the PR's synthetic `--tag level` cases, writes both totals tables and `compare` output to the job summary, and flags PRs that edit `bench/cases/*`, `bench.py`, `bench.yml`, or `bench-private.yml`.
- **Private real-photo benchmark:** [`.github/workflows/bench-private.yml`](../.github/workflows/bench-private.yml) runs only on `push` to `main` and `workflow_dispatch` (never on fork PRs). It suppresses tool stdout/stderr and prints only `bench.py summary` totals, verified leak-free by [`test_bench_summary.py`](../claim-detective/tests/unit/test_bench_summary.py).

### Setting up the private benchmark repository

1. Create a private repository (e.g., `claim-detective-bench`) containing `cases/` with consented real photos and ground-truth JSON cases.
2. Generate an SSH key pair (`ssh-keygen -t ed25519 -N "" -f bench_deploy_key`).
3. Add `bench_deploy_key.pub` to the private repo under **Settings → Deploy keys** as **read-only** (leave write access unchecked).
4. In `shanefaux-framework` → **Settings → Environments**, create `private-bench` restricted to branch `main`.
5. Under `private-bench`, add secret `BENCH_DEPLOY_KEY` (private key contents) and variable `BENCH_PRIVATE_REPO` (`git@github.com:<owner>/claim-detective-bench.git`).
6. Delete the local private key copy once stored in GitHub.
