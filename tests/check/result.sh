#!/usr/bin/env bash
# Env: RESULTS - how the jobs folders, tests and journey ended, in this order
[[ "$RESULTS" =~ ^success\ success\ (success|skipped)$ ]]
