import requests
r = requests.get(
    "https://api.crossref.org/works",
    params={"query": "cardiology deep learning", "rows": 3, "mailto": "your_email@example.com"},
    timeout=20
)
for item in r.json()["message"]["items"]:
    print(item.get("DOI"), item.get("title", [""])[0], item.get("container-title", [""])[0])
