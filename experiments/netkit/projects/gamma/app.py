"""A program without netkit."""
import sys
from urllib.request import urlopen

for path in ("/one", "/two"):
    print(urlopen(sys.argv[1] + path).status)
