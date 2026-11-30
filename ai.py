"""Triage helpers. Rule-based classifier always works; Groq is used when a key is set."""
import json, os, re, sys, urllib.error, urllib.request

CATEGORIES = ["Database", "Connectivity", "Performance", "Access", "Data Quality", "Application Error", "Other"]
PRIORITIES = ["P1", "P2", "P3", "P4"]

RULES = {
    "Access": ["password", "login", "log in", "permission", "access", "locked out", "account", "denied", "reset"],
    "Connectivity": ["connect", "connection", "vpn", "network", "dns", "unreachable", "refused", "offline"],
    "Performance": ["slow", "latency", "minutes", "seconds", "lag", "cpu", "takes", "hang"],
    "Data Quality": ["duplicate", "missing", "totals", "wrong", "inflated", "incorrect", "mismatch", "report"],
    "Database": ["database", "sql", "constraint", "query", "deadlock", "locked", "unique", "foreign key"],
    "Application Error": ["error", "crash", "exception", "500", "stack trace", "outage", "down"],
}
P1_WORDS = ["all users", "outage", "production down", "critical", "data loss"]
P2_WORDS = ["urgent", "revenue", "blocked", "many customers", "many users", "crash", "latency", "cannot reach"]
P4_WORDS = ["how do i", "how can", "question", "feature request", "would like", "low priority"]

def load_env(path=".env"):
    if not os.path.exists(path): return
    for line in open(path):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

def has_key():
    load_env(); return bool(os.environ.get("GROQ_API_KEY"))

def classify_rules(subject, description):
    text = f"{subject} {description}".lower()
    scores = {c: sum(k in text for k in kws) for c, kws in RULES.items()}
    cat = max(scores, key=scores.get) if max(scores.values()) > 0 else "Other"
    if any(w in text for w in P1_WORDS): pri = "P1"
    elif any(w in text for w in P4_WORDS): pri = "P4"
    elif any(w in text for w in P2_WORDS): pri = "P2"
    else: pri = "P3"
    return cat, pri

def chat(prompt, max_tokens=1500):
    """Returns model text, or None if there is no key or the request failed (reason printed to stderr)."""
    load_env()
    key = os.environ.get("GROQ_API_KEY")
    if not key: return None
    body = json.dumps({"model": os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b"),
                       "messages": [{"role": "user", "content": prompt}],
                       "temperature": 0.2, "max_tokens": max_tokens}).encode()
    req = urllib.request.Request("https://api.groq.com/openai/v1/chat/completions", body,
        {"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "ticket-system/1.0"})
    try:
        return json.load(urllib.request.urlopen(req, timeout=30))["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as e:
        print(f"[AI unavailable: HTTP {e.code} {e.read().decode(errors='ignore')[:200]}]", file=sys.stderr)
    except Exception as e:
        print(f"[AI unavailable: {e}]", file=sys.stderr)
    return None

def classify(subject, description):
    """Returns (category, priority, source). Falls back to rules if AI fails or answers badly."""
    prompt = ("Classify this support ticket. Reply with JSON only: "
              '{"category": one of %s, "priority": one of P1 (outage/critical), P2 (major impact), P3 (normal), P4 (question/low)}.\n\n'
              "Subject: %s\nDescription: %s") % (CATEGORIES, subject, description)
    out = chat(prompt)
    if out:
        m = re.search(r"\{.*?\}", out, re.S)
        try:
            d = json.loads(m.group(0))
            if d.get("category") in CATEGORIES and d.get("priority") in PRIORITIES:
                return d["category"], d["priority"], "ai"
        except Exception:
            pass
    return (*classify_rules(subject, description), "rules")

def draft_reply(ticket, hits):
    good = [(s, d) for s, d in hits if s > 0.12]
    ctx = "\n\n".join(f"[{d['id']}] {d['title']}\nCause: {d['cause']}\nFix: {d['fix']}" for _, d in good)
    prompt = (f"Write a short, polite first reply to this customer from a support agent. Use ONLY the KB articles "
              f"below for any technical advice and cite the ID. If none apply, do not guess: say we are investigating "
              f"and ask for error messages, timestamps and steps to reproduce.\n\nKB:\n{ctx or '(no matching articles)'}\n\n"
              f"Customer: {ticket['customer']}\nSubject: {ticket['subject']}\nDescription: {ticket['description']}")
    out = chat(prompt)
    if out: return out.strip(), "ai"
    if good:
        _, d = good[0]
        return (f"Hi {ticket['customer']},\n\nThanks for reporting this. This looks similar to a known issue: {d['title']} [{d['id']}].\n"
                f"Likely cause: {d['cause']}\nSuggested fix: {d['fix']}\n\nPlease try this and tell us the result.\n", "template")
    return (f"Hi {ticket['customer']},\n\nThanks for reporting this. We are investigating. To help us, please send the exact "
            f"error message, when it started, and the steps to reproduce it.\n", "template")
