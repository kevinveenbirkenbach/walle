#!/bin/bash
end() { echo "level 9" >"$SAVE"; kill -KILL $$; }
trap end TERM
echo ready
while true; do sleep 0.1; done
