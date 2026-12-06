"""Serve the portfolio replay demo on loopback with no external dependencies."""

import argparse
import asyncio
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from benchmark import FIXTURES, case_events, load_cases
from experiment import open_index, run_replay

DEMO = Path(__file__).resolve().parent / "demo"
CASES = {case["id"]: case for case in load_cases(FIXTURES / "demo_cases.json")}
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/replay.js": ("replay.js", "text/javascript; charset=utf-8"),
    "/audio/reuse.wav": ("audio/reuse.wav", "audio/wav"),
    "/audio/late-detail.wav": ("audio/late-detail.wav", "audio/wav"),
    "/audio/blinking-red.wav": ("audio/blinking-red.wav", "audio/wav"),
}


async def compare(case, database, delay_ms):
    baseline = await run_replay(case_events(case), database, delay_ms=delay_ms)
    speculative = await run_replay(case_events(case), database, speculative=True,
                                   delay_ms=delay_ms)
    return dict(baseline=baseline, speculative=speculative)


class DemoHandler(BaseHTTPRequestHandler):
    def send_content(self, content, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        request = urlsplit(self.path)
        if request.path in ASSETS:
            filename, mime = ASSETS[request.path]
            self.send_content((DEMO / filename).read_bytes(), mime)
        elif request.path == "/api/cases":
            self.send_content(json.dumps([
                dict(id=case["id"], title=case["title"], partial=case["partial"],
                     final=case["final"],
                     audio=f'/audio/{case["id"]}.wav' if f'/audio/{case["id"]}.wav' in ASSETS else None)
                for case in CASES.values()
            ]).encode(), "application/json")
        elif request.path == "/api/replay":
            params = parse_qs(request.query)
            case = CASES.get(params.get("case", [""])[0])
            try:
                delay_ms = int(params.get("delay_ms", ["150"])[0])
            except ValueError:
                self.send_error(400, "Delay must be an integer")
                return
            if case is None or not 0 <= delay_ms <= 500:
                self.send_error(400, "Select a known case and a delay between 0 and 500 ms")
                return
            with open_index() as database:
                result = asyncio.run(compare(case, database, delay_ms))
            self.send_content(json.dumps(result).encode(), "application/json")
        else:
            self.send_error(404)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=8000, type=int)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), DemoHandler) as server:
        print(f"Open http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
