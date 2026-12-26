#!/bin/bash
printf "%s\n" "$@"
cat "$2"
echo "override=${MESA_GL_VERSION_OVERRIDE-none}"
