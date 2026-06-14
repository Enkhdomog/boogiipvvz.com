#!/usr/bin/env python3
"""
BOOGIIPVVZ Shared Database Server
- Serves static files (HTML, CSS, images, etc.)
- Exposes /api/data (GET) and /api/save (POST) for shared JSON database
- All devices on the same network share the same database.json
"""

import http.server
import json
import os
import socketserver
import socket
import sys
import threading
from urllib.parse import urlparse

DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'database.json')
PORT = 8000

def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return "127.0.0.1"

def read_db():
    if not os.path.exists(DB_FILE):
        return {}
    try:
        with open(DB_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return {}

def write_db(data):
    with open(DB_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

_db_lock = threading.Lock()

class BoogiiHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=os.path.dirname(os.path.abspath(__file__)), **kwargs)

    def add_cors_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def do_OPTIONS(self):
        self.send_response(200)
        self.add_cors_headers()
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == '/api/data':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.add_cors_headers()
            self.end_headers()
            with _db_lock:
                data = read_db()
            self.wfile.write(json.dumps(data, ensure_ascii=False).encode('utf-8'))
            return

        super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == '/api/save':
            length = int(self.headers.get('Content-Length', 0))
            body = self.rfile.read(length)
            try:
                incoming = json.loads(body.decode('utf-8'))
                with _db_lock:
                    db = read_db()
                    # incoming is {key: value} — merge into db
                    for k, v in incoming.items():
                        if v is None:
                            db.pop(k, None)
                        else:
                            db[k] = v
                    write_db(db)
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.add_cors_headers()
                self.end_headers()
                self.wfile.write(b'{"ok":true}')
            except Exception as e:
                self.send_response(400)
                self.add_cors_headers()
                self.end_headers()
                self.wfile.write(json.dumps({"error": str(e)}).encode())
            return

        if parsed.path == '/api/fetch_sheet':
            length = int(self.headers.get('Content-Length', 0))
            body = self.rfile.read(length)
            try:
                import re
                import urllib.request
                incoming = json.loads(body.decode('utf-8'))
                sheet_url = incoming.get('url', '')
                
                sheet_id = ''
                is_published = False
                
                if '/spreadsheets/d/e/' in sheet_url:
                    match = re.search(r'/spreadsheets/d/e/([a-zA-Z0-9-_]+)', sheet_url)
                    if match:
                        sheet_id = match.group(1)
                        is_published = True
                else:
                    match = re.search(r'/spreadsheets/d/([a-zA-Z0-9-_]+)', sheet_url)
                    if match:
                        sheet_id = match.group(1)
                
                if not sheet_id:
                    raise Exception("Google Sheet URL буруу байна.")
                
                if is_published:
                    fetch_url = f"https://docs.google.com/spreadsheets/d/e/{sheet_id}/pub?output=tsv"
                else:
                    fetch_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=tsv"
                
                req = urllib.request.Request(fetch_url, headers={'User-Agent': 'Mozilla/5.0'})
                with urllib.request.urlopen(req, timeout=10) as response:
                    tsv_text = response.read().decode('utf-8')
                
                self.send_response(200)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.add_cors_headers()
                self.end_headers()
                self.wfile.write(json.dumps({"ok": True, "data": tsv_text}, ensure_ascii=False).encode('utf-8'))
            except Exception as e:
                import traceback
                print(f"Error fetching sheet: {e}", file=sys.stderr)
                traceback.print_exc()
                self.send_response(400)
                self.add_cors_headers()
                self.end_headers()
                self.wfile.write(json.dumps({"error": str(e)}, ensure_ascii=False).encode('utf-8'))
            return

        self.send_response(404)
        self.end_headers()

    def log_message(self, format, *args):
        # Suppress noisy per-request logs; only log errors
        if args and len(args) >= 2 and str(args[1]) not in ('200', '304'):
            super().log_message(format, *args)

if __name__ == '__main__':
    # Ensure stdout handles UTF-8 correctly in case of Windows console restrictions
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except AttributeError:
        pass

    local_ip = get_local_ip()
    print("=" * 60)
    print("  BOOGIIPVVZ SHARED DATABASE SERVER")
    print("=" * 60)
    print()
    print(f"  PC:      http://localhost:{PORT}/index.html")
    print(f"  Mobile:  http://{local_ip}:{PORT}/index.html")
    print(f"  Admin:   http://{local_ip}:{PORT}/admin.html")
    print()
    print("  Ensure all devices are on the same WiFi network!")
    print()
    print("  Ctrl+C to stop the server.")
    print("=" * 60)

    # Initialize empty DB if not exists
    if not os.path.exists(DB_FILE):
        write_db({})
        print("\n  Created database.json file.")

    with socketserver.ThreadingTCPServer(("", PORT), BoogiiHandler) as httpd:
        httpd.allow_reuse_address = True
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n\n  Server stopped.")
            httpd.shutdown()
