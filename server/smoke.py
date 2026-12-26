"""Integration checks against a live server using disposable projects."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from os import environ
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import json
import sys
import uuid

def rpc(key, method, **params):
    data = json.dumps(dict(id=1, jsonrpc="2.0", method=method, params=params)).encode()
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if key:
        headers["Authorization"] = "Bearer " + environ[key]
    with urlopen(Request(environ["MCP_URL"], data, headers), timeout=10) as r:
        return json.load(r)

def call(key, name, **args):
    r = rpc(key, "tools/call", name="cassette_"+name, arguments=args)
    if "error" in r or r["result"].get("isError"):
        return None
    return r["result"]["structuredContent"]

def persisted(cid):
    c = call("READER", "get", id=cid)
    assert c["state"] == "verified" and len(c["history"]) == 5
    assert c["sha256"] == sha256(b"synthetic proof").hexdigest()
    assert c["actor"] != c["verifier"] and c["threads"] == ["synthetic"]
    print("verified history and digest",cid)

if len(sys.argv)>1:
    persisted(sys.argv[1])
    sys.exit()

try:
    rpc(None, "ping")
    raise AssertionError("Missing authentication")
except HTTPError as e:
    assert e.code == 401
assert rpc("READER","initialize",protocolVersion="2025-06-18")["result"]["protocolVersion"] == "2025-06-18"
assert len(rpc("READER","tools/list")["result"]["tools"]) == 2
assert len(rpc("WORKER","tools/list")["result"]["tools"]) >= 7
title = "smoke-"+str(uuid.uuid4())
assert call("READER","create",project="smoke-a",title=title) is None
assert call("OTHER","create",project="smoke-a",title=title) is None
c = call("WORKER","create",project="smoke-a",title=title,human="test",agent="run",threads=["synthetic"])
cid = c["id"]
assert call("OTHER","get",id=cid) is None
assert call("OTHER","claim",id=cid,revision=1) is None
assert call("OTHER","list",project="smoke-a") is None
assert all(x["id"]!=cid for x in call("OTHER","list")["items"])
for args in ({}, {"project":"smoke-a"}):
    assert any(x["id"]==cid for x in call("READER","list",**args)["items"])
assert call("WORKER","edit",id=cid,revision=1,acceptance="digest")["revision"]==2
assert call("WORKER","edit",id=cid,revision=1,title="stale") is None
actors=["WORKER","REVIEWER"]
with ThreadPoolExecutor(2) as pool:
    results=list(pool.map(lambda key:call(key,"claim",id=cid,revision=2),actors))
assert results.count(None)==1
review=actors[results.index(None)]
worker=actors[1-results.index(None)]
assert call(review,"submit",id=cid,revision=3,evidence="wrong actor") is None
assert call(worker,"submit",id=cid,revision=3,evidence="x"*32769) is None
assert call(worker,"submit",id=cid,revision=3,evidence="synthetic proof")["state"]=="submitted"
verify={"id":cid,"revision":4,"pass":True,"verdict":"checked"}
assert call(worker,"verify",**verify) is None
assert call(review,"verify",**verify)["state"]=="verified"
print("auth, ACL, project filters, stale edit, race 1/2, proof limits, independent review OK")
persisted(cid)

def new(**fields):
    card=call("WORKER","create",project="smoke-a",title=title,**fields)
    assert card,fields.keys()
    return card

def change(c,op,who="WORKER",**fields):
    return call(who,op,id=c["id"],revision=c["revision"],**fields)

def finish(c):
    claimed=change(c,"claim")
    assert claimed
    delivered=change(claimed,"submit",evidence="ok")
    assert delivered
    return change(delivered,"verify","REVIEWER",verdict="checked",**{"pass":True})

epic=new(kind="epic",kill_test="stop after pilot")
first=new(parent=epic["id"],phase="icebox",checklist=["checked"])
second=new(parent=epic["id"],depends_on=[first["id"]])
assert not change(first,"claim") and not change(second,"claim") and not change(epic,"claim")
assert not change(first,"edit",depends_on=[second["id"]])
assert not change(first,"edit",depends_on=[epic["id"]])
other=call("OTHER","create",project="smoke-b",title=title)
assert not change(first,"edit",depends_on=[other["id"]])
first=change(first,"edit",phase="ready",before="before",after="after")
first=change(first,"claim")
assert not change(first,"submit",evidence="incomplete")
note=change(first,"note",text="Tried A",approach="A",reason="too slow")
assert note["lease_until"]==first["lease_until"] and note["dead_paths"][0]["approach"]=="A"
first=change(note,"progress",completed=["checked"],tokens_used=100)
first=change(first,"submit",evidence="ok")
first=change(first,"verify","REVIEWER",verdict="checked",**{"pass":True})
second=finish(second)
epic=finish(epic)
assert epic["state"]=="verified"
assert change(first,"reopen",reason="change inputs")
for item in [second,epic]:
    updated=call("READER","get",id=item["id"])
    assert updated["phase"]=="stale" and not updated["available"]
    assert updated["history"][-1]["action"]=="cassette_invalidate"
print("graph, cycles, ACL, checklist, notes, stale cascade OK")
