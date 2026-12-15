"""A stand-in for a running server, for the tests of the kill scripts.

    python stub_server.py <server name> [child]

Listens on a free port of 127.0.0.1, prints the port on its first line, and answers every GET with
200 and `{}`, naming itself in the `Server` header as it was told: `strings-separator/0.0.0`, say,
or the name of another program, which the scripts must leave alone. It ends when its standard
input closes, so it never outlives the test that started it.

With the word `child` it also starts a program of its own, as a server does that opens a browser,
and prints that program's process number on its second line. The child sleeps for a minute and
ends by itself.
"""

import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    server_version = sys.argv[1] if len(sys.argv) > 1 else "stub/0"

    def do_GET(self) -> None:
        body = b"{}"
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


def _end_with_the_input() -> None:
    sys.stdin.buffer.read()
    os._exit(0)


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    print(server.server_address[1], flush=True)
    if "child" in sys.argv[2:]:
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(child.pid, flush=True)
    threading.Thread(target=_end_with_the_input, daemon=True).start()
    server.serve_forever()


if __name__ == "__main__":
    main()
