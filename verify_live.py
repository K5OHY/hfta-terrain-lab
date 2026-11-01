"""Bounded smoke checks against the running local app."""
import requests

base = "http://127.0.0.1:8502"
profile = "meters\n" + "\n".join(f"{i * 30} 100" for i in range(148))
offered = {a["id"] for a in requests.get(base + "/api/options", timeout=5).json()["antennas"]}
assert not offered & {"v_qw", "v_gp", "v_hw", "v_58"} or __import__("os").environ.get("ENABLE_VERTICALS") == "1"
for ant, n in [(a, n) for a, n in [("dipole", 1), ("3el", 4), ("v_qw", 1), ("v_gp", 1), ("v_hw", 1), ("v_58", 1)] if a in offered]:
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
for url in ["/", "/static/app.js?v=15", "/static/refinement.css?v=6"]:
    requests.get(base + url, timeout=5).raise_for_status()
print("Input rejection, grid lookup and all page assets OK")
