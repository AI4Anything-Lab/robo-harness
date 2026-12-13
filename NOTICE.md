# Attribution and asset provenance

Robo Harness is an independent project maintained by AI4Anything-Lab.

## Upstream code

Robo is based on [Mistral Vibe](https://github.com/mistralai/mistral-vibe), licensed
under Apache-2.0. Existing copyright and license notices are retained. The
inherited Python distribution name, version and command aliases remain for
compatibility; Robo source release tags identify this project's deliverables.
This project is not endorsed or supported by Mistral AI.

## Robotics dependencies

MuJoCo and Robosuite are installed as optional dependencies, with their own
licenses and notices. Robo's task adapters do not confer ownership of their
models or assets. Refer to the upstream projects and installed distributions
for their notices:
[MuJoCo](https://github.com/google-deepmind/mujoco) and
[Robosuite](https://github.com/ARISE-Initiative/robosuite).

## H1 experiment asset

The bundled h1-v8-v9 geometry helper and its documentation are the frozen assets
from the project's RSI experiments: v8 promotion, v9 independent replication.
The original bundle SHA-256 is
`5ff54ea07319e6e6a069a1274abd4c2f9c7a35ceb795c49f69ddcaaf8675bee8`.
The [manifest](vibe/core/hardware/capabilities/h1_v8/manifest.json) records component
hashes and original experiment locations. Those locations are provenance records,
not public download or installation prerequisites. Source experiment reports
were not all publicly distributed. The frozen files must not be silently edited
or relabeled after adaptation.

## Demonstration media

The policies in `docs/demos` are original model output from the identified
simulation runs. The [Stack example](examples/robo/stack-rgbd.py.txt) is
hand-written. The [report preview](docs/assets/robo-stack.gif) shows a new
execution of the archived Stack policies on seed 1202. The [comparison
clip](docs/assets/robo-stack-1203.mp4) pairs the archived policies with the
example in two new simulations on seed 1203. See the [trial data](docs/assets/stack-comparison.json)
for policy hashes and results. Earlier videos and summaries carry per-run provenance in
[docs/demos](docs/demos/README.md) and the
[showcase evidence](https://github.com/AI4Anything-Lab/robo-showcase/tree/main/evidence).
They are selected evidence, not a complete benchmark dataset. Rendered industrial
backgrounds are presentation layers, not actor observations or physical facilities.

The [offline replay](docs/assets/stack-1203.zip) contains a new pair of local
simulations of the published policies and RGB-D example on seed 1203.
The [clearance variant](examples/robo/stack-clearance.py.txt) is a separate
hand-written experiment. The [axis variant](examples/robo/stack-axis.py.txt)
adapts its approach and settling time. The [suite dashboard](docs/assets/robo-variation.zip)
and [preview](docs/assets/robo-variation.png) show nine fresh local simulations
of the archived policies. The replay and benchmark templates embed Lucide icons and their
ISC and MIT notices, which remain in the generated HTML.

The [3D Stack Lab](docs/assets/robo-lab.zip) replays paired MuJoCo simulations.
The [animated preview](docs/assets/robo-lab.gif) samples layout 1203 at 10 Hz.
The 3D scene reconstructs poses after the simulation using Panda visual meshes
from [robosuite 1.5.2](https://github.com/ARISE-Initiative/robosuite), with
display-specific table geometry, colors, shadows and lighting. The HTML carries
the upstream robosuite notices, the [Three.js](https://github.com/mrdoob/three.js/tree/r180)
and [fflate](https://github.com/101arrowz/fflate) MIT licenses, and the
[jsdiff](https://github.com/kpdecker/jsdiff) BSD notice in the bundled
script. The page also includes the [Lucide](https://lucide.dev/license)
ISC and Feather MIT notices. Keep these notices with any extracted assets.
The [lower-release policy](examples/robo/stack-gentle.py.txt) is a separate
hand-written example developed after inspecting seed 2025. The
[Stack100 notes](docs/stack100.md) describe the evaluation and source hashes.

The [release parameter grid](docs/release-lab.md) derives from the Axis
example. The selected and trimmed policies are separate local variants.
The displayed points for layout 2297 come from the policy's recorded
RGB-D observation. The filter illustration uses the same observed band.

Unless a file or dependency carries a separate notice, this repository uses
[Apache-2.0](LICENSE). Keep separate dependency and media notices with redistributed
assets.
