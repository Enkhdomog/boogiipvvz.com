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

def merge_json_lists(local_val, fb_val, key_field):
    is_string_format = isinstance(local_val, str) or isinstance(fb_val, str)
    try:
        local_list = json.loads(local_val) if isinstance(local_val, str) else local_val
    except:
        local_list = []
    try:
        fb_list = json.loads(fb_val) if isinstance(fb_val, str) else fb_val
    except:
        fb_list = []
        
    if not isinstance(local_list, list): local_list = []
    if not isinstance(fb_list, list): fb_list = []
    
    merged_items = {}
    for item in local_list + fb_list:
        if not isinstance(item, dict):
            continue
        key_val = item.get(key_field)
        if not key_val:
            continue
        key_val = str(key_val)
        existing = merged_items.get(key_val)
        if existing:
            ts_existing = existing.get('ts', 0) or 0
            ts_item = item.get('ts', 0) or 0
            if ts_item > ts_existing:
                merged_items[key_val] = item
            elif ts_item == ts_existing:
                if item.get('status') != existing.get('status') and item.get('status') == 'payment_approved':
                    merged_items[key_val] = item
                else:
                    merged_items[key_val] = {**existing, **item}
        else:
            merged_items[key_val] = item
            
    res_list = list(merged_items.values())
    if key_field == 'number':
        try:
            res_list.sort(key=lambda x: int(x.get('number', 0)))
        except:
            pass
    elif key_field == 'id':
        try:
            res_list.sort(key=lambda x: x.get('ts', 0) or 0)
        except:
            pass
            
    if is_string_format:
        return json.dumps(res_list, ensure_ascii=False)
    return res_list

def merge_json_dicts(local_val, fb_val):
    is_string_format = isinstance(local_val, str) or isinstance(fb_val, str)
    try:
        local_dict = json.loads(local_val) if isinstance(local_val, str) else local_val
    except:
        local_dict = {}
    try:
        fb_dict = json.loads(fb_val) if isinstance(fb_val, str) else fb_val
    except:
        fb_dict = {}
        
    if not isinstance(local_dict, dict): local_dict = {}
    if not isinstance(fb_dict, dict): fb_dict = {}
    
    merged_dict = {**fb_dict, **local_dict}
    if is_string_format:
        return json.dumps(merged_dict, ensure_ascii=False)
    return merged_dict

def merge_db_objects(local_db, fb_db):
    if not isinstance(local_db, dict):
        return fb_db or {}
    if not isinstance(fb_db, dict):
        return local_db or {}

    merged = {}
    all_keys = set(local_db.keys()) | set(fb_db.keys())
    for k in all_keys:
        val_local = local_db.get(k)
        val_fb = fb_db.get(k)
        
        if val_local is None:
            merged[k] = val_fb
        elif val_fb is None:
            merged[k] = val_local
        else:
            if k == 'boogiipvvz_tickets':
                merged[k] = merge_json_lists(val_local, val_fb, 'number')
            elif k in ('boogiipvvz_requests', 'boogiipvvz_shop_orders', 'boogiipvvz_live_chats', 'boogiipvvz_spin_winners'):
                merged[k] = merge_json_lists(val_local, val_fb, 'id')
            elif k in ('boogiipvvz_settings', 'boogiipvvz_spins'):
                merged[k] = merge_json_dicts(val_local, val_fb)
            else:
                merged[k] = val_local if val_local else val_fb
    return merged

_db_lock = threading.Lock()
import queue
sync_queue = queue.Queue()

def trigger_firebase_sync():
    sync_queue.put(True)

def firebase_sync_worker():
    import urllib.request
    import time
    fb_url = "https://boogiipvvz-default-rtdb.asia-southeast1.firebasedatabase.app/boogiipvvz.json"
    
    while True:
        try:
            # Wait for a sync request
            sync_queue.get()
            
            # Coalesce multiple sync requests into one (wait 0.2s and drain queue)
            time.sleep(0.2)
            while not sync_queue.empty():
                try:
                    sync_queue.get_nowait()
                except queue.Empty:
                    break
            
            # 1. Fetch data from Firebase (no lock)
            req = urllib.request.Request(fb_url, method="GET")
            with urllib.request.urlopen(req, timeout=10) as response:
                fb_data = json.loads(response.read().decode('utf-8'))
                
            if not fb_data or not isinstance(fb_data, dict):
                continue
                
            # 2. Acquire lock, merge and write locally
            data_bytes = None
            with _db_lock:
                local_db = read_db()
                merged_db = merge_db_objects(local_db, fb_data)
                
                # If local file needs updating
                if merged_db != local_db:
                    write_db(merged_db)
                    
                # If Firebase needs updating
                if merged_db != fb_data:
                    data_bytes = json.dumps(merged_db, ensure_ascii=False).encode("utf-8")
            
            # 3. PUT back to Firebase (no lock!)
            if data_bytes is not None:
                req_put = urllib.request.Request(fb_url, data=data_bytes, method="PUT")
                req_put.add_header("Content-Type", "application/json")
                with urllib.request.urlopen(req_put, timeout=10) as resp:
                    pass
        except Exception as e:
            print(f"Error in firebase_sync_worker: {e}", file=sys.stderr)
        finally:
            try:
                sync_queue.task_done()
            except:
                pass

def start_periodic_sync():
    # Start the worker thread
    threading.Thread(target=firebase_sync_worker, daemon=True).start()
    
    # Start the periodic trigger loop
    def trigger_loop():
        import time
        # Initial sync trigger
        trigger_firebase_sync()
        while True:
            time.sleep(15)
            trigger_firebase_sync()
            
    threading.Thread(target=trigger_loop, daemon=True).start()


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
                trigger_firebase_sync()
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

        if parsed.path == '/api/upload':
            from urllib.parse import parse_qs
            import re
            query = parse_qs(parsed.query)
            filename = query.get('filename', ['upload.bin'])[0]
            # Sanitize filename (allow letters, digits, underscores, dashes, dots)
            filename = re.sub(r'[^a-zA-Z0-9_.-]', '', filename)
            if not filename:
                filename = 'upload.bin'
            
            # Save into images/ folder
            images_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'images')
            os.makedirs(images_dir, exist_ok=True)
            filepath = os.path.join(images_dir, filename)
            
            try:
                length = int(self.headers.get('Content-Length', 0))
                chunk_size = 64 * 1024
                remaining = length
                with open(filepath, 'wb') as f:
                    while remaining > 0:
                        to_read = min(chunk_size, remaining)
                        chunk = self.rfile.read(to_read)
                        if not chunk:
                            break
                        f.write(chunk)
                        remaining -= len(chunk)
                
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.add_cors_headers()
                self.end_headers()
                self.wfile.write(json.dumps({
                    "ok": True,
                    "url": f"images/{filename}"
                }).encode('utf-8'))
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
                with urllib.request.urlopen(req, timeout=20) as response:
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

    # Start bi-directional Firebase sync
    start_periodic_sync()

    with socketserver.ThreadingTCPServer(("", PORT), BoogiiHandler) as httpd:
        httpd.allow_reuse_address = True
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n\n  Server stopped.")
            httpd.shutdown()
