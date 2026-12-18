"""A stand-in for a running server, for the tests of the kill scripts.

    python stub_server.py <server name> [child] [ending | closing]

Listens on a free port of 127.0.0.1, prints the port on its first line, and answers every GET with
200 and `{}`, naming itself in the `Server` header as it was told: `strings-separator/0.0.0`, say,
or the name of another program, which the scripts must leave alone. A POST it does not take, as a
server that knows no quit (501). It ends when its standard input closes, so it never outlives the
test that started it.

With the word `child` it also starts a program of its own, as a server does that opens a browser,
and prints that program's process number on its second line. The child sleeps for a minute and
ends by itself.

With the word `ending` it answers POST /api/quit as the program's server does (`{"ending": true}`),
printing the line `quit`, and then does not end: a server that says it ends and stays.

With the word `closing` it answers the quit so too, then stops listening while its process stays
until its input closes: as kill.bat sees a server that ended and whose process number Windows gave
to another program meanwhile.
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

    def do_POST(self) -> None:
        if not {"ending", "closing"} & set(sys.argv[2:]) or self.path != "/api/quit":
            self.send_error(501, f"Unsupported method ({self.command!r})")  # (as the standard library says it)
            return
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
        print("quit", flush=True)
        body = b'{"ending": true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        if "closing" in sys.argv[2:]:
            threading.Thread(target=self.server.shutdown, daemon=True).start()  # (main then stops listening)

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
    reader = threading.Thread(target=_end_with_the_input, daemon=True)
    reader.start()
    server.serve_forever()
    server.server_close()
    reader.join()  # (only after a quit in `closing`: the process stays, listening no more, until its input closes)


if __name__ == "__main__":
    main()
