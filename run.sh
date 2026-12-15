#!/bin/sh
# Starts the Strings Separator. On the first run uv fetches Python and the packages (pyproject.toml,
# uv.lock); nothing else has to be installed.
#   ./run.sh                      the page in the browser, on the usual port (5959, or the next free one when that is taken)
#   ./run.sh 5960                 the page on that port
#   ./run.sh piece.mid            the page with that file open (a port may follow: ./run.sh piece.mid 5960)
#   ./run.sh list piece.mid       a command of the program (list, render): whatever is written goes to it
# ./kill.sh ends the servers that are running, whatever their ports.
if ! command -v uv >/dev/null 2>&1; then
  echo "uv was not found. Install it once (https://docs.astral.sh/uv/):"
  echo "  curl -LsSf https://astral.sh/uv/install.sh | sh"
  echo "and run this file again."
  exit 1
fi
# With nothing after it the page is started (strings-separator serve).
if [ $# -eq 0 ]; then set -- serve; fi
exec uv run --project "$(dirname "$0")" strings-separator "$@"
