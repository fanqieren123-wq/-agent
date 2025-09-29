import requests
r = requests.get("https://api.biorxiv.org/details/biorxiv/2024-01-01/2024-12-31", timeout=30).json()
for x in r.get("collection", [])[:5]:
    print(x["doi"], x["title"], x["authors"])
