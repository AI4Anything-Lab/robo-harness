# Design notes for offline robot evaluation

These recommendations extend the [offline lab](offline-lab.md). The links point
to the source revisions reviewed for each design choice.

## Reproduce the trial

[LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO/blob/4f0dd188960c25b608babc7de34e1e20a9d1306f/libero/libero/benchmark/__init__.py#L152-L165)
loads initial states by task. [OpenVLA](https://github.com/openvla/openvla/blob/7a359de9bb8be6fd3c232d189784920dbc93391c/experiments/robot/libero/run_libero_eval.py#L147-L168)
selects a state by episode index for each task. For Robo, save the ordered
list of scene and seed pairs before starting, along with policy hashes and
simulator versions. Seeds are compact, but a changed simulator can produce a
different start. Compare initial observations before claiming a paired gain.

## Count every requested episode

[LeRobot](https://github.com/huggingface/lerobot/blob/be0caf614a60ee92cf9bd05f4e843ba910e7da5c/src/lerobot/scripts/lerobot_eval.py#L714-L746)
keeps episode seeds, rewards and success alongside aggregate counts.
[robomimic](https://github.com/ARISE-Initiative/robomimic/blob/ae5799f0fae05c4559ee1f9645b0f77eb5251929/robomimic/scripts/run_trained_agent.py#L117-L158)
checks task success separately from termination and records rollout length.
For Robo, keep the independent verdict, action count, control cycles, errors
and cleanup status together for each episode. Show each scene's counts beside
the overall count so a scene with more seeds has a visible effect on the total.

For example, if one trial passes, one fails verification, one crashes and a
fourth never starts, report **1 of 4 requested trials passed**. Label the error
and unstarted trial separately. Reporting 1 of 2 verified trials alone hides
the interruption. Require clean shutdown for a suite pass and preserve the
verifier's verdict even when cleanup fails.

## Keep reports optional

[ManiSkill](https://github.com/haosulab/ManiSkill/blob/3124fcd69a6009f1e993a345dec62fe9f2e52240/mani_skill/utils/wrappers/record.py#L191-L201)
offers separate trajectory and video controls. For Robo, checkpoint a small
machine-readable summary after each episode and link to detailed reports
when available. Skipping previews saves rendering time and disk space at the
cost of visual context. A missing preview should leave the verdict unchanged.
