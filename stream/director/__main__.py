"""`python -m stream.director`: run the director (restructure P3).

The one entry module of this process; the logic is in
stream/director/service.py. The systemd unit stream-director.service runs
`python -m stream.director` from the repo root once the owner has edited it;
until then the shim at `director/service.py` calls the same `main()`.
"""

import sys

from stream.director.service import main

if __name__ == "__main__":
    sys.exit(main())
