"""Compares the classifier against my manual labels in demo_data.py."""
import ai
from demo_data import DEMO

def score(fn, name):
    cat = pri = 0
    for _, _, subj, desc, c, p in DEMO:
        rc, rp, *_ = fn(subj, desc)
        cat += rc == c; pri += rp == p
    n = len(DEMO)
    print(f"{name:<12} category {cat}/{n} = {cat/n:.0%}   priority {pri}/{n} = {pri/n:.0%}")

score(ai.classify_rules, "rule-based")
if ai.has_key(): score(ai.classify, "AI (Groq)")
else: print("AI (Groq)    skipped - no GROQ_API_KEY in .env")
