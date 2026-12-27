"""Bounded smoke checks against the running local app."""
import requests

base = "http://127.0.0.1:8502"
profile = "meters\n" + "\n".join(f"{i * 30} 100" for i in range(148))
for ant, n in [("dipole", 1), ("3el", 4), ("vert", 1)]:
    response = requests.post(base + "/api/analyze", json=dict(ant=ant, n=n, h_ft=140,
                            band="20m", profile_text=profile), timeout=15)
    response.raise_for_status()
    result = response.json()
    assert len(result["gain"]) == len(result["flat"]) == len(result["delta"]) == 360
    assert len(result["heights_ft"]) == n
    assert all(abs(a - b) < 0.02 for a, b in zip(result["gain"], result["flat"]))
    print(ant, "OK", result["model"]["label"], result["summary"]["peak"])
invalid = requests.post(base + "/api/analyze", json=dict(lat=100), timeout=5)
assert invalid.status_code == 422
assert requests.get(base + "/api/find", params=dict(q="FN31pk"), timeout=5).status_code == 200
for url in ["/", "/static/app.js?v=18", "/static/workbench.css?v=3"]:
    requests.get(base + url, timeout=5).raise_for_status()
print("Input rejection, grid lookup and all page assets OK")
