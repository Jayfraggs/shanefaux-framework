# Blind Measuring (`investigate/blind.py` & `blind_check.py`)

Sources: [`blind.py`](../../claim-detective/scripts/investigate/blind.py), [`blind_check.py`](../../claim-detective/scripts/investigate/blind_check.py) · Tests: [`tests/test_blind.py`](../../claim-detective/tests/test_blind.py), [`tests/test_blind_agent.py`](../../claim-detective/tests/test_blind_agent.py), [`tests/safety/test_safety_guards.py`](../../claim-detective/tests/safety/test_safety_guards.py).

Prevents confirmation bias by sealing the claimed value before measuring, checking task prompts for leaks, grading role separation (`BLIND` / `NOT BLIND`), and treating post-reveal edits as immutable `post_reveal` runs.

## `blind.py` subcommands

### `seal`
Stores the claim with a random salt in `sealed.json`; writes only the SHA-256 hash into `case.json` (optionally hashing source `--media` files too).

```bash
python3 claim-detective/scripts/investigate/blind.py seal \
  --case-dir cases/demo --claim 79 --unit in --claim-text "He is 6'7\"" --json
```

### `lock`
Locks clicked/confirmed points, method (`plane`, `depth`, `fall`, `homography`, `projectile`, `collision`, `buoyancy`), reference size, tolerances, and horizon hash before revealing the claim. Re-locking after reveal creates an immutable `post_reveal_lock` run file.

```bash
python3 claim-detective/scripts/investigate/blind.py lock \
  --case-dir cases/demo --points points.json --method depth \
  --ref 80 --tol 0.02 --err 3.0 --horizon 360 --json
```

### `reveal`
Verifies both `sealed.json` and `lock.json` hashes before judging the saved measurement `--run` JSON against the claim. Fails with exit `2` if `lock` has not run or if either file was modified.

```bash
python3 claim-detective/scripts/investigate/blind.py reveal \
  --case-dir cases/demo --run result.json \
  --intake-session s1 --measurer-session s2 --task "Measure subject top and base" --json
```

## `blind_check.py` subcommands

- **`check-task`:** checks `--text` or `--file` for leaked numbers or biased words.
- **`mask-caption`:** draws an opaque mask over `--box` on a **copy** of `--image`, writing `--out`.
- **`status`:** evaluates `--intake-session`, `--measurer-session`, `--task`, and `--caption-visible` to label the run `blind` or `not_blind`.

[`card.py`](evidence-card.md) renders `POST-REVEAL` and `BLIND` / `NOT BLIND` badges directly from these fields.
