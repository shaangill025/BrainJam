"""One report, written for netkit 3.1."""
import sys

import netkit

client = netkit.Client(sys.argv[1])
for path in ("/one", "/two"):
    print(client.get(path)[0])
