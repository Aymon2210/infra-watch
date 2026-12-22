"""Simulated internal service for safe outage, latency and recovery drills."""
import argparse
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

failure_flag=Path(os.getenv("FAILURE_FLAG","/tmp/infra-watch-down"))
slow_flag=Path(os.getenv("SLOW_FLAG","/tmp/infra-watch-slow"))

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path!="/health": self.send_error(404);return
        down=failure_flag.exists()
        if slow_flag.exists() and not down: time.sleep(.85)
        body=b'{"status":"unavailable"}' if down else b'{"status":"ok"}'
        self.send_response(503 if down else 200);self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--host",default="127.0.0.1");p.add_argument("--port",type=int,default=8001)
    a=p.parse_args()
    with ThreadingHTTPServer((a.host,a.port),Handler) as server: server.serve_forever()
