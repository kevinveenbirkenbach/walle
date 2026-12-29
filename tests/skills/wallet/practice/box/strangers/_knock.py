import http.client
import sys

line = http.client.HTTPConnection(sys.argv[1], int(sys.argv[2]), timeout=3)
line.request("GET", "/wallet/walle/master")
print(line.getresponse().status, end="")
