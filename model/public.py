"""Public interface of the model group (restructure P9, design section 5).

The scheduler's inference job is the one caller outside `model/` and the research
scripts; it imports this module inside the function, so the heavy model stack
loads on the first inference only, as before.
"""

from model.predict import NoModelArtifact, predict

__all__ = ["NoModelArtifact", "predict"]
