import re, json, sys
def extract(html):
    parts = re.findall(r'streamController\.enqueue\((".*?")\);', html, re.S)
    s = "".join(json.loads(p) for p in parts)
    return json.loads(s.split("\n")[0])
def decode(arr):
    memo = {}
    def v(i):
        if isinstance(i, int) and i < 0:
            return {-5: None, -7: None, -1: None}.get(i, None)
        if i in memo: return memo[i]
        x = arr[i]
        if isinstance(x, dict):
            o = {}; memo[i] = o
            for k, val in x.items():
                o[arr[int(k[1:])]] = v(val)
            return o
        if isinstance(x, list):
            if x and isinstance(x[0], str) and x[0] in ("D", "P", "Z", "$"):
                return x
            o = []; memo[i] = o
            o.extend(v(j) for j in x); return o
        return x
    return v(0)
if __name__ == "__main__":
    d = decode(extract(open(sys.argv[1]).read()))
    json.dump(d, open(sys.argv[2], "w"), default=str)
