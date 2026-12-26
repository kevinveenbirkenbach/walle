#!/bin/bash
echo x >>"$HOME/starts"
case "$MENU_ENDS" in
  closed) exit 0 ;;
  crashed_once)
    [ "$(wc -l <"$HOME/starts")" -ge 2 ] && exit 0
    kill -SEGV $$
    ;;
  broken) exit 1 ;;
  stopped)
    touch "$HOME/stop"
    exit 143
    ;;
esac
