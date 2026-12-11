import json, sys, time, urllib.request, urllib.parse
out=[]; cur=None
while True:
    q={"type":"incident","per_page":"100"}
    if cur: q["cursor"]=cur
    url="https://www.cloudflarestatus.com/api/v3/history?"+urllib.parse.urlencode(q)
    d=json.load(urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0"}),timeout=30))
    out+=d["result"]; cur=d["result_info"].get("next_cursor")
    print(len(out), out[-1]["starts_at"], file=sys.stderr, flush=True)
    if not cur or not d["result"]: break
    time.sleep(0.5)
json.dump(out, open(sys.argv[1],"w"))
