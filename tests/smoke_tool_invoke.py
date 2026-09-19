import sys, requests
payload={"jsonrpc":"2.0","id":"smoke","method":"tool.invoke","params":{"tool":"search_boedoc","input":{"query":"contrato administrativo","lang":"es"}}}
r=requests.post("http://localhost:8000/mcp/tool.invoke", json=payload, timeout=10)
r.raise_for_status()
data=r.json()["result"]["data"]
assert data and data[0].get("boe_id") and data[0]["chunks"][0].get("chunk_sha256")
print("SMOKE OK", data[0]["boe_id"], data[0]["chunks"][0]["chunk_sha256"][:12])
