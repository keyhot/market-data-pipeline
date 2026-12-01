"""Keep pytest's assertion rewriting on the shared helpers of this directory.

`_wp_helpers` is not a test module, but its helpers used to live in one, so
their `assert` messages were rewritten. Registering it keeps the failure
output the same after the split.
"""

import pytest

pytest.register_assert_rewrite("_wp_helpers")
