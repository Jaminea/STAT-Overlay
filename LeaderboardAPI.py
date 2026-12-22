import tkinter as tk
from tkinter import scrolledtext, messagebox, ttk
import http.client
import json

import urllib.parse

PIKA_API_KEY = ""  # Paste your PikaNetwork API key here.


def fetch_player_stats(username):
    conn = http.client.HTTPSConnection("stats.pika-network.net")
    headers = {
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0",
        "X-Api-Key": PIKA_API_KEY,
    }
    safe_username = urllib.parse.quote(username)
    endpoint = f"/api/profile/{safe_username}"

    print("DEBUG → Endpoint:", endpoint)

    try:
        conn.request("GET", endpoint, headers=headers)
        res = conn.getresponse()
        status_code = res.status
        data = res.read().decode("utf-8")
        conn.close()
        return status_code, (json.loads(data) if data else None)
    except Exception as e:
        messagebox.showerror("Error", f"Failed to fetch stats:\n{e}")
        return None, None



def extract_stat(stats, key):
    try:
        entries = stats.get(key, {}).get("entries", [])
        return next((int(entry["value"]) for entry in entries if isinstance(entry, dict) and "value" in entry), 0)
    except Exception:
        return 0

def on_fetch(event=None):
    username = entry.get().strip()
    if not username:
        messagebox.showwarning("Warning", "Please enter a username.")
        return

    status_code, stats = fetch_player_stats(username)
    neat_box.delete("1.0", tk.END)
    json_box.delete("1.0", tk.END)

    if status_code is None:
        neat_box.insert(tk.END, "Error fetching data.")
        return

    neat_box.insert(tk.END, f"Status Code: {status_code}\n\n")

    if not stats:
        neat_box.insert(tk.END, "No data found or invalid response.")
        return

    # Extract core stats
    kills = extract_stat(stats, "Kills")
    final_kills = extract_stat(stats, "Final kills")
    wins = extract_stat(stats, "Wins")
    beds_destroyed = extract_stat(stats, "Beds destroyed")
    win_streak = extract_stat(stats, "Highest winstreak reached")
    
    deaths = extract_stat(stats, "Deaths")
    final_deaths = extract_stat(stats, "Final deaths")
    kdr = round(kills / max(1, deaths), 2)
    fkdr = round(final_kills / max(1, final_deaths), 2)

    # Neat formatted output
    display_text = f"""
Username: {username}

Kills: {kills}
Final Kills: {final_kills}
Wins: {wins}
Beds Destroyed: {beds_destroyed}
Win Streak: {win_streak}

KDR: {kdr}
FKDR: {fkdr}
"""
    neat_box.insert(tk.END, display_text.strip())
    json_box.insert(tk.END, json.dumps(stats, indent=4))

# --- GUI Setup ---
root = tk.Tk()
root.title("PikaNetwork Stats Tester")
root.geometry("600x500")
root.configure(bg="#1e1e1e")

label = tk.Label(root, text="Enter Username:", font=("Arial", 12, "bold"), fg="#00ccff", bg="#1e1e1e")
label.pack(pady=10)

entry = tk.Entry(root, font=("Arial", 12), width=30)
entry.pack(pady=5)
entry.bind("<Return>", on_fetch)  # Press Enter to fetch

notebook = ttk.Notebook(root)
notebook.pack(expand=True, fill="both", padx=10, pady=10)

# Neat tab
neat_frame = tk.Frame(notebook, bg="#1e1e1e")
neat_box = scrolledtext.ScrolledText(neat_frame, wrap=tk.WORD, font=("Courier New", 10), bg="#252526", fg="white")
neat_box.pack(expand=True, fill="both", padx=10, pady=10)
notebook.add(neat_frame, text="Neat Stats")

# JSON tab
json_frame = tk.Frame(notebook, bg="#1e1e1e")
json_box = scrolledtext.ScrolledText(json_frame, wrap=tk.WORD, font=("Courier New", 10), bg="#252526", fg="white")
json_box.pack(expand=True, fill="both", padx=10, pady=10)
notebook.add(json_frame, text="Raw JSON")

root.mainloop()
