"""Two reports over one connection. It needs netkit 2.4: version 3.1 has no `session`."""
import sys

import netkit

shared = netkit.Session()
for path in ("/one", "/two"):
    print(netkit.Client(sys.argv[1], session=shared).get(path)[0])
