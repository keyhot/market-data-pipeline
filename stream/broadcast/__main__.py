"""`python -m stream.broadcast`: run the broadcast manager (restructure P3).

The one entry module of this process; the logic is in
stream/broadcast/service.py. The systemd unit stream-broadcast.service runs
`python -m stream.broadcast` from the repo root once the owner has edited it;
until then the shim at `broadcast/service.py` calls the same `main()`.
"""

import sys

from stream.broadcast.service import main

if __name__ == "__main__":
    sys.exit(main())
