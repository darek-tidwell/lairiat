#!/bin/sh
# Starts the hub and opens the screen. Ctrl+C stops it.
exec python3 "$(dirname "$0")" serve --open
