# Stack100

[Open the 3D lab](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both&lang=en) and
select **Stack100** to inspect every layout. The [data file](assets/stack100.json)
contains 700 recorded trials across two sets of 100 layouts.
[Start with one pair](#first-contribution) or [rebuild all seven runs](#rebuild-the-evidence).

[Follow-up study](release-lab.md) · 35 release settings and 1,000 more trials, including an arm that never moves on layout 2297.

## What changed

A simulated Franka Panda must put the red block on the green block and let go.
Both policies can reach all six targets and still fail the task. Robosuite's
Stack check must pass and both cubes must stay below 0.01 m/s linear speed
and 0.1 rad/s angular speed for 20 consecutive control cycles. The
[verifier](../vibe/hardware_sim/adapter.py) can inspect simulator state.
The policies use RGB-D observations with the H1 geometry library off.

All policies in this table are hand-written. The first four form a two-by-two
comparison. The fifth was developed after inspecting the first set.

| Policy | Jaw direction | Final settling steps | Release target above estimated support | Passed | Failed check | Motion stopped |
|---|---|---:|---:|---:|---:|---:|
| [RGB-D](../examples/robo/stack-rgbd.py.txt) | Default | 3 | 30 mm | 78 | 15 | 7 |
| Axis only | From cube separation | 3 | 30 mm | 83 | 17 | 0 |
| RGB-D + 2 | Default | 5 | 30 mm | 92 | 1 | 7 |
| [Axis + 2](../examples/robo/stack-axis.py.txt) | From cube separation | 5 | 30 mm | 99 | 1 | 0 |
| [Lower release](../examples/robo/stack-gentle.py.txt) | From cube separation | 5 | 24 mm | 100 | 0 | 0 |

The first set uses **2000–2099**. Each row keeps all 100 requested trials.
All starts match by initial observation digest within each layout. Every
trial confirmed stop, disarm, lease release and shutdown. No model calls
or physical robots were involved.

- Raising the final settling budget from three to five changed 14 failed
  checks to passes with default jaws. Each of those misses recorded 19
  stable cycles. The same seven motions still hit their step limit.
- With only the jaw heuristic, six of the seven stopped trials passed.
  The seventh, 2049, reached verification and failed. Seed 2041 went from
  pass to fail. These changes explain why a net gain can hide a regression.
- For RGB-D versus Axis + 2, 78 pairs both passed, 14 changed from failed
  to passed and one failed on both sides. Seven pairs were inconclusive
  because the RGB-D arm stopped before verification. The 21 additional
  passes include those seven stops.
- On [2025](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&f=117&mode=both&lang=en),
  Axis + 2 recorded 14 stable cycles in 135 cycles total. Lowering the
  commanded release height by 6 mm gave 25 stable cycles in 137 total.
  Across the 99 shared passes, the change cost 0.96 control cycles on average.

## A second set

We fixed the lower-release policy before running **2100–2199**.
Both Axis + 2 and Lower release passed all 100. Mean control cycles were
142.69 and 143.52 respectively. The second set shows the cost of the
change and no measured gain in pass count. Control cycles are simulator
steps, independent of wall-clock duration.

The first set informed the release-height change. Both sets are now public.
Treat them as regression cases when iterating. Disclose which cases informed
your changes and keep fresh layouts separate. A repeat run on the same seeds
checks reproducibility. It adds no independent layouts. The data measures
fixed programs for upright cubes in one simulator and camera setup. It
cannot establish a model's ability to write policies or physical robot safety.

## First contribution

Can you keep seed 2025 steady in **fewer than 137 cycles** with the same
verification and cleanup? The final two programs differ by a 6 mm target
change and a comment. Make your own copy in a new local directory.
All commands below run from the [source checkout](getting-started.md).

```sh
mkdir -p robo-runs
cp -n examples/robo/stack-gentle.py.txt robo-runs/my-stack.py
./robo compare stack --seeds 2025 --baseline examples/robo/stack-axis.py.txt \
  --candidate robo-runs/my-stack.py --orbit --open
```

Edit the copy, then rerun that comparison. Check the independent verdict,
total cycles, control errors and cleanup. Keep thresholds and simulator
settings fixed. Avoid per-seed coordinates. A useful report can include
just one reproducible failure and the relevant line or timestamp.

For a broader comparison use fresh output directories. Each set takes
several minutes and used roughly 330 MB on the reference Mac even without
video. The comparison script uses the Python standard library.

```sh
./robo bench stack100 --policy stack=robo-runs/my-stack.py --no-video --out robo-runs/mine
uv run --no-project --python 3.12 scripts/robo_stack100.py compare robo-runs/mine --against gentle
./robo bench stack-next100 --policy stack=robo-runs/my-stack.py --no-video --out robo-runs/next
uv run --no-project --python 3.12 scripts/robo_stack100.py compare robo-runs/next --against gentle
```

The script also accepts `--against axis`. It rejects interrupted or
incomplete summaries and unsupported errors. It reports unmatched starts
separately. A step-limit stop makes a pair inconclusive. Cycle deltas
use only matched pairs where both passed. A negative delta means fewer
cycles. For other kinds of failure use the original `bench.md` and
`bench.json`. Review both for sensitive information before sharing.

## Rebuild the evidence

The [simulation code](https://github.com/AI4Anything-Lab/robo-harness/tree/ea1fcc13303ab3b8f054c72eb401d9669a5721f9)
ran on macOS arm64, Python 3.12.7, MuJoCo 3.3.7, robosuite 1.5.2,
OpenCV 4.11.0.86 and NumPy 1.26.4. A changed renderer or machine can produce a
different initial observation hash even for the same seed. Prefer running
both policies locally when hashes differ.

The two generated variants change only the final settling count, removing
an obsolete comment when needed. The following POSIX shell commands create
seven fresh runs and validate the summaries. A suite exits 1 for any non-pass.
The loop continues on 1 to retain those outcomes. It stops on setup errors
or cancellation. Allow about 2.4 GB for the run directories on this platform.

```sh
mkdir -p robo-runs/study
uv run --no-project --python 3.12 scripts/robo_stack100.py variants robo-runs/study/variants
for suite in stack100 stack-next100
do
  policies="axis gentle"
  if [ "$suite" = stack100 ]
  then
    policies="rgbd axis3 rgbd5 axis gentle"
  fi
  for name in $policies
  do
    file="examples/robo/stack-$name.py.txt"
    if [ "$name" = axis3 ] || [ "$name" = rgbd5 ]
    then
      file="robo-runs/study/variants/$name.py.txt"
    fi
    ./robo bench "$suite" --policy "stack=$file" --no-video \
      --out "robo-runs/study/$suite-$name" || [ "$?" -eq 1 ] || exit 2
  done
done
uv run --no-project --python 3.12 scripts/robo_stack100.py pack robo-runs/study robo-runs/study/results.json
```

In the [compact JSON](assets/stack100.json), array index zero refers to
`first_seed`. Each following index increments the seed by one. A suite
shares one array of starting hashes. Each policy has its own plan and
policy SHA-256, counts and ordered results. Each record keeps the release
check, stable check and cycles, total cycles, errors and cleanup confirmation.
A null total for a stopped motion means the full cycle count was unavailable.
Raw camera frames, source text, host paths and per-run identifiers stay local.
