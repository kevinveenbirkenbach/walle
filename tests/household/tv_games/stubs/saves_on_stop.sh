#!/bin/bash
end() { echo x >"$RESUME"; sleep 0.1; echo x >"$SAVE"; exit 0; }
trap end TERM
echo ready
while true; do sleep 0.1; done
