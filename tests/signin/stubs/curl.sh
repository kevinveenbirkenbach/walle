#!/usr/bin/env bash
body="$(sed -n 's/^output = "\(.*\)"$/\1/p')"
echo '<d:href>/remote.php/dav/files/walle/%1B%5B31mkeys.kdbx</d:href>' >"$body"
printf 207
