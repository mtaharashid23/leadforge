import time

from leadforge.runner.context import Ctx
from leadforge.runner.queue import Job
from leadforge.runner.registry import handler


@handler("demo.count")
def demo_count(ctx: Ctx, job: Job) -> None:
    """Phase 0 end-to-end demo: count to `steps`, reporting progress after each step."""
    steps = int(job.payload["steps"])
    step_seconds = float(job.payload.get("step_seconds", 1))

    ctx.progress(0, steps, "starting")
    for i in range(1, steps + 1):
        time.sleep(step_seconds)
        ctx.heartbeat()  # raises LeaseLost if another worker took over
        ctx.progress(i, steps, f"step {i} of {steps}")
    ctx.finish()
