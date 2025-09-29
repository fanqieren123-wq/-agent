import requests
r = requests.get(
    "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
    params={"query": "cancer genomics", "format": "json", "pageSize": 5},
    timeout=20
).json()
for hit in r["resultList"]["result"]:
    print(hit.get("title"), hit.get("doi"), hit.get("pmcid"))
