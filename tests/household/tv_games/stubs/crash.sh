#!/bin/bash
echo x >"$RESUME"
kill -SEGV $$
