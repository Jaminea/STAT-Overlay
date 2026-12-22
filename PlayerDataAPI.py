import http.client
import json

PIKA_API_KEY = ""  # Paste your PikaNetwork API key here.


def fetch_player_stats(username):
    conn = http.client.HTTPSConnection("stats.pika-network.net")
    headers = {"Accept": "application/json", "X-Api-Key": PIKA_API_KEY}
    endpoint = f"/api/profile/{username}"
    try:
        conn.request("GET", endpoint, headers=headers)
        res = conn.getresponse()
        status = res.status
        data = res.read().decode("utf-8")
        conn.close()
        return status, json.loads(data) if data else None
    except Exception as e:
        return None, {"error": str(e)}

if __name__ == "__main__":
    print("PikaNetwork Stats Tester")
    print("Type a username to fetch stats (or type 'exit' to quit)\n")

    while True:
        username = input("Enter username: ").strip()
        if username.lower() == "exit":
            break
        if not username:
            continue

        status, stats = fetch_player_stats(username)
        print("=" * 60)
        print(f"Username: {username}")
        print(f"Status Code: {status}")
        print("Response JSON:")
        print(json.dumps(stats, indent=4))
        print()
