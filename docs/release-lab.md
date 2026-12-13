# How one depth sample stopped a simulated arm

[Try 35 release settings](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both&lang=en&panel=tune) ·
[Inspect the red points](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2297&mode=both&lang=en&panel=cloud) ·
[Browse every evaluation](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2297&mode=both&lang=en&panel=scores&layout=2297&policy=selected)

Robo runs restricted Python policies in a simulated Panda workcell. All
trials below used RGB-D, H1 off and zero model calls. The website and
[offline ZIP](assets/robo-lab.zip?raw=true) replay recordings. The CLI runs
new simulations. On a supported Mac, start from [the checkout](getting-started.md).

## A one-cycle difference

On layout 2025, [Axis](../examples/robo/stack-axis.py.txt) released the
red block and reached its targets. Only 14 stable cycles remained by the
end of the retreat. A pass requires the official Stack release check and
20 consecutive stable cycles. The limits on both cubes are 0.01 m/s linear
speed and 0.1 rad/s angular speed. The verifier can see simulator state.

```sh
./robo compare stack --seeds 2025 --release-mm 29 --settle-steps 4 --orbit --open
```

The offset is the commanded gripper target above the **estimated** top of
the green block. It is not a measured drop distance. Settling steps apply
only to the final retreat. Both flags are required. The reference is
Axis at 30 mm and 5 steps. For arbitrary edits use `--baseline` and
`--candidate` with reviewed source files.

| Offset | Retreat steps | Stable cycles | Total cycles | Result |
|---:|---:|---:|---:|---|
| 30 mm | 5 | 14 | 135 | Failed |
| 24 mm | 5 | 25 | 137 | Passed |
| 29 mm | 3 | 19 | 133 | Failed |
| 29 mm | 4 | 20 | 134 | Passed |

On this one layout, 27 of 35 combinations passed. The
[selection rule](../scripts/robo_release.py) was fixed before evaluation.
Among passes, minimize total cycles, maximize stable cycles, prefer a
higher target, then fewer retreat steps. Four settings tied at 134 cycles
with 20 stable cycles. The tie-break picked
[29 mm and 4 steps](../examples/robo/stack-selected.py.txt).
At 20 Hz, one control cycle is 50 ms of simulated time.

Each grid cell comes from an independent run. The player reuses the
verified Axis recording as side A, including for the re-run of Axis
itself. The two 2025 reference tracks match the original paired replay.
The generator checks byte equality before sharing any pose or camera data.
No intermediate settings are interpolated.

## A failure before motion

All three release policies failed on [layout 2297](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2297&mode=both&lang=en&f=90).
None dispatched an action. One of the 47 samples in the top 3 mm of the
red cloud extended the measured Y span to 90.277 mm. This exceeded the
policy's 80 mm limit. Changing release height cannot fix that observation.

```sh
./robo compare stack --seeds 2297 --baseline examples/robo/stack-selected.py.txt --candidate examples/robo/stack-trim.py.txt --orbit --open
```

The [new policy](../examples/robo/stack-trim.py.txt) first tries the same
measurement. Only if a span is too wide does it keep points within 40 mm
of the band mean along **both** horizontal axes. It requires at least 90%
of the band to remain, then reapplies the original sample count and size
checks. On 2297, 46 of 47 points remained and the span fell to 42.316 mm.
The arm completed nine actions in 153 cycles with 22 stable cycles.
The inactive side holds the initial frame. Its zero cycles still count
as a failure.

## What carried over

| Layouts | Axis | Lower release | 29 mm, 4 steps | With filter |
|---|---:|---:|---:|---:|
| 2000–2099 | 99/100 | 100/100 | 100/100 | 100/100 |
| 2100–2199 | 100/100 | 100/100 | 100/100 | 100/100 |
| 2200–2299 | 99/100 | 99/100 | 99/100 | 100/100 |
| 2300–2399 | n/a | n/a | 100/100 | 100/100 |

The first two sets were already public. We froze the 29 mm policy before
running 2200–2299. On the **99 shared passes**, it used 0.83 fewer cycles
on average than Axis and 1.57 fewer than Lower release. Eleven of those
passes had exactly 20 stable cycles. Fewer cycles leave less room for
variation. There was no gain in pass count on this set.

The filter was developed **after** inspecting 2297. On the subsequent
2300–2399 set, both policies passed all 100 and averaged 141.43 cycles.
Across the 400 settings of the scene, 2297 was the only layout where
the compact results differed. This establishes a specific repair. The
data do not establish an overall success-rate gain or performance on
physical robots. All four sets are now public regression cases.

The data files contain 1,700 suite runs on 400 distinct layouts, plus
35 tuning runs on one of those layouts. The extra replays are excluded
from those counts. For each layout the starting observation hashes must
match before results can be paired. All reported runs confirmed shutdown.

| Evidence | Contents |
|---|---|
| [Original Stack100](assets/stack100.json) | 700 trials across five policies on the first set and two on the second |
| [Release study](assets/stack-release.json) | 35 tuning records, their track digests and 500 suite trials |
| [Filter study](assets/stack-recovery.json) | 500 suite trials with the filter and its comparison on 2300–2399 |

## First contribution

Can you get a verified pass in **133 cycles or fewer** on 2025 and keep
2297 passing? Start by copying the filter example to an ignored directory.

```sh
mkdir -p robo-runs
cp examples/robo/stack-trim.py.txt robo-runs/my-stack.py
./robo compare stack --seeds 2025 2297 --baseline examples/robo/stack-trim.py.txt --candidate robo-runs/my-stack.py --orbit --open
```

Run once before editing to establish the baseline. Edit the copy and run
the comparison again. Keep the verifier, sensor access and scene settings
fixed. Use observed points and avoid hard-coded layout coordinates.
A new failing seed with a short explanation is useful on its own.
Share the reviewed `comparison.md`, the policy diff and the relevant
moment. Full reports include frames and source text.

For a wider check, compare a complete local run with the published filter.

```sh
./robo bench stack-recovery100 --policy stack=robo-runs/my-stack.py --no-video --out robo-runs/my-check
uv run --no-project --python 3.12 scripts/robo_stack100.py compare robo-runs/my-check --against trim
```

Report every requested trial. Treat different observation hashes as
unmatched. Report interrupted or unverified runs separately. Compare
cycle counts only on shared passes. Prefer locally paired runs when a
machine or renderer produces different initial observations.

## Rebuild the studies

The [release runs](https://github.com/AI4Anything-Lab/robo-harness/tree/59c0c642efb997accf028c22ee7f52b84114fbf1)
and [filter runs](https://github.com/AI4Anything-Lab/robo-harness/tree/d1adce0eb3addc63326034c5e33e0248a6614ccf)
used Python 3.12.7 on macOS arm64, MuJoCo 3.3.7, robosuite 1.5.2, OpenCV
4.11.0.86 and NumPy 1.26.4. Run the following from a clean current checkout
with `uv sync --locked --extra simulator`. Use a new directory and allow
several GB for local evidence. Each suite exits 1 on a non-pass. The
loop keeps those outcomes and stops on cancellation or setup errors.

```sh
study=robo-runs/release-study
uv run --no-sync python -m scripts.robo_release "$study/capture"
cmp "$study/capture/selected.py.txt" examples/robo/stack-selected.py.txt
for suite in stack100 stack-next100 stack-release100 stack-recovery100
do
  policies="selected trim"
  if [ "$suite" = stack-release100 ]
  then
    policies="axis gentle selected trim"
  fi
  for name in $policies
  do
    ./robo bench "$suite" --policy "stack=examples/robo/stack-$name.py.txt" \
      --no-video --out "$study/$suite-$name" || [ "$?" -eq 1 ] || exit 2
  done
done
uv run --no-sync python -m scripts.robo_release_study "$study" "$study/release.json"
uv run --no-sync python -m scripts.robo_release_study "$study" "$study/recovery.json" --recovery
```

The grid builder cross-checks the historical 2025 controls. The packer
checks policy SHA-256, seed order, plan hashes, cleanup, initial
observations and verifier outcomes before exporting. The source revision
will reflect your own checkout. For a fresh [viewer build](offline-lab.md#build-the-viewer)
reuse the captured grid with `--grid "$study/capture"`.
