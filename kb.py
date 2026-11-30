"""Searches the knowledge base from the SQL Troubleshooting KB project (kb/index.json)."""
import json, math, os, re
from collections import Counter

STOP = set("a an the is are of to in on for and or with my i it this that when but not do does how why what after even".split())

def tok(text):
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w in STOP: continue
        for suf in ("ing", "es", "s", "ed"):
            if w.endswith(suf) and len(w) - len(suf) >= 3:
                w = w[:-len(suf)]; break
        out.append(w)
    return out

_docs = _vecs = _idf = None

def _load():
    global _docs, _vecs, _idf
    path = os.path.join(os.path.dirname(__file__), "kb", "index.json")
    _docs = json.load(open(path))
    _vecs = [Counter(tok(d["title"] * 2 + " " + d["symptom"] + " " + d["keywords"] + " " + d["cause"])) for d in _docs]
    df = Counter(t for v in _vecs for t in v)
    _idf = {t: math.log((1 + len(_docs)) / (1 + c)) + 1 for t, c in df.items()}

def search(query, k=3):
    if _docs is None: _load()
    w = lambda v: {t: c * _idf.get(t, 1) for t, c in v.items()}
    qv = w(Counter(tok(query))); qn = math.sqrt(sum(x * x for x in qv.values())) or 1
    res = []
    for d, v in zip(_docs, _vecs):
        dv = w(v); dn = math.sqrt(sum(x * x for x in dv.values())) or 1
        res.append((sum(qv[t] * dv.get(t, 0) for t in qv) / (qn * dn), d))
    return sorted(res, key=lambda x: -x[0])[:k]
