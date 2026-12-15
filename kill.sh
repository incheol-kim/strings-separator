#!/bin/sh
# Ends the Strings Separator servers that are running on this computer (the page's server, started
# by run.sh), on whatever port they were started.
#   ./kill.sh            every Strings Separator server that is running
#   ./kill.sh 5960       only the one on that port (several ports may be written)
#   ./kill.sh list       only says which are running: nothing is ended
# They are found by asking: every program that listens on this computer's own address
# (127.0.0.1) is asked who it is, and only one that answers as a Strings Separator is ended. It is
# asked to end as Ctrl+C would; when it does not, it is ended outright. Other programs are left
# alone. Nothing is lost by it but what was not saved in the page.
if ! command -v curl >/dev/null 2>&1; then
  echo "curl was not found: it is what asks a server who it is. Install curl and run this file again."
  exit 1
fi
only=""
list=""
for word in "$@"; do
  case "$word" in
    list) list=yes ;;
    *) only="$only $word " ;;
  esac
done

# Every process that listens on this computer's own address, "pid port" a line, by whichever tool
# this system has.
listeners() {
  if command -v lsof >/dev/null 2>&1; then
    lsof -nP -iTCP -sTCP:LISTEN 2>/dev/null | awk '$9 ~ /^127\.0\.0\.1:/ { split($9, at, ":"); print $2, at[2] }'
  elif command -v ss >/dev/null 2>&1; then
    ss -ltnpH 2>/dev/null | awk '$4 ~ /^127\.0\.0\.1:/ && match($0, /pid=[0-9]+/) { split($4, at, ":"); print substr($0, RSTART + 4, RLENGTH - 4), at[2] }'
  fi | sort -u
}

# Whether what listens on a port ($1) is a Strings Separator: the server names itself in its answer.
# Nothing else is taken for proof (a command line is none: the project's own folder bears the name,
# and so does every program started from it). It is asked directly, whatever proxy is set.
ours() {
  curl -s -m 1 --noproxy '*' -D - -o /dev/null "http://127.0.0.1:$1/api/status" 2>/dev/null | tr -d '\r' | grep -qi '^server: strings-separator/'
}

still_there() {
  listeners | awk -v port="$1" '$2 == port' | grep -q .
}

found=0
failed=0
for pair in $(listeners | tr ' ' ':'); do
  pid=${pair%%:*}
  port=${pair##*:}
  if [ -n "$only" ]; then
    case "$only" in *" $port "*) ;; *) continue ;; esac
  fi
  ours "$port" || continue
  found=$((found + 1))
  if [ -n "$list" ]; then
    echo "A Strings Separator server is running on port $port (process $pid)."
    continue
  fi
  kill -INT "$pid" 2>/dev/null
  for _ in 1 2 3 4 5 6; do
    still_there "$port" || break
    sleep 0.5
  done
  if still_there "$port"; then
    kill -TERM "$pid" 2>/dev/null
    sleep 1
  fi
  if still_there "$port"; then
    echo "The Strings Separator server on port $port (process $pid) could not be ended."
    failed=$((failed + 1))
  else
    echo "Ended the Strings Separator server on port $port (process $pid)."
  fi
done
if [ "$found" -eq 0 ]; then
  if [ -n "$only" ]; then echo "No Strings Separator server is running on port$only"; else echo "No Strings Separator server is running."; fi
fi
[ "$failed" -eq 0 ]
