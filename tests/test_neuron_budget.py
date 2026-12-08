"""Neuron budget uses the higher of the local counter and Cloudflare's own figure, and the measured image cost.
Run: python3 tests/test_neuron_budget.py"""
import json, os, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "worker"))
tmp = tempfile.mkdtemp(); os.environ.update(CF_ACCOUNT_ID="acct", CF_API_TOKEN="tok", QUOTA_FILE=os.path.join(tmp, "quota.json"))
import llm

ok = 0
actual = {"v": None, "calls": 0}
def fake_actual():
    actual["calls"] += 1; return actual["v"]
llm.cf_actual_today = fake_actual
reset = lambda: llm._actual.update(at=0, day=None, neurons=None, counted=0)

# 1. measured image cost
assert llm.NEURONS_PER_IMAGE == 172.8; ok += 1
# 2. analytics not readable -> local counter only (same as before)
reset(); llm._count("cf_neurons", 500)
assert llm.neurons_today() == 500; ok += 1
# 3. analytics higher (R&D used the account) -> analytics wins
reset(); actual["v"] = 8000.0
assert llm.neurons_today() == 8000.0; ok += 1
# 4. calls counted after the read are added on top, and analytics is not re-read within the TTL
n = actual["calls"]; llm._count("cf_neurons", 172.8)
assert abs(llm.neurons_today() - 8172.8) < 1e-6 and actual["calls"] == n; ok += 1
# 5. budget stops before the cap using the account figure: 8172.8 + 1000 > 9000
try:
    llm._budget(1000); raise AssertionError("should stop")
except llm.QuotaExhausted:
    ok += 1
# 6. analytics lower than local -> local wins
reset(); actual["v"] = 10.0
assert llm.neurons_today() == 672.8; ok += 1
# 7. no Cloudflare keys -> no analytics call
reset(); n = actual["calls"]; os.environ.pop("CF_API_TOKEN")
assert llm.neurons_today() == 672.8 and actual["calls"] == n; ok += 1
# 8. the real reader fails soft (no network/permission) -> None
os.environ["CF_API_TOKEN"] = "tok"
import importlib; real = importlib.reload(llm).cf_actual_today
import urllib.request
def boom(*a, **k): raise OSError("offline")
urllib.request.urlopen = boom
assert real() is None; ok += 1
print(f"neuron budget: {ok}/8 OK")
