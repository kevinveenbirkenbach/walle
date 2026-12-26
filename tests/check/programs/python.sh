#!/usr/bin/env bash
# Param: $@ - what the step would give to python; the file test_broken.py counts as red
echo "$*" >>ran
[[ "$*" != *test_broken.py ]]
