import urllib.request
import json

url = "https://boogiipvvz-default-rtdb.asia-southeast1.firebasedatabase.app/boogiipvvz.json"
payload = {
    "boogiipvvz_auth": None,
    "boogiipvvz_pw": None,
    "boogiipvvz_cart": None,
    "boogiipvvz_chat_name": None,
    "boogiipvvz_chat_phone": None
}

req = urllib.request.Request(
    url,
    data=json.dumps(payload).encode('utf-8'),
    headers={'Content-Type': 'application/json'},
    method='PATCH'
)

try:
    with urllib.request.urlopen(req) as response:
        print("Cleanup Status:", response.status)
        print("Response:", response.read().decode())
except Exception as e:
    print("Error:", e)
