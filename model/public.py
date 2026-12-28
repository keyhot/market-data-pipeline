"""Public interface of the model group (restructure P9, design section 5).

The scheduler's jobs are the only callers outside `model/` and the research
scripts; they import this module inside the function, so the heavy model stack
loads on the first inference only, as before.
"""

from model.predict import NoModelArtifact, predict
from model.size_shadow import guess_size, judge_sizes

__all__ = ["NoModelArtifact", "guess_size", "judge_sizes", "predict"]
