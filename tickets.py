"""Command-line ticket and incident tracker.  Run: python tickets.py --help"""
import argparse, random, sys
from datetime import datetime, timedelta, timezone
import ai, kb, reports
from db import conn, init_db, log, now

TRANSITIONS = {
    "New": {"In Progress", "Escalated"},
    "In Progress": {"Escalated", "Resolved"},
    "Escalated": {"In Progress", "Resolved"},
    "Resolved": {"Closed", "In Progress"},
    "Closed": set(),
}

def get(c, tid):
    t = c.execute("SELECT * FROM tickets WHERE id=?", (tid,)).fetchone()
    if not t: sys.exit(f"No ticket #{tid}")
    return t

def cmd_init(a):
    init_db(); print("Database ready.")

def cmd_create(a):
    c = conn()
    cat, pri = (a.category, a.priority) if a.category and a.priority else ai.classify_rules(a.subject, a.description)
    cur = c.execute("INSERT INTO tickets(customer,product,subject,description,category,priority,created_at) VALUES(?,?,?,?,?,?,?)",
                    (a.customer, a.product, a.subject, a.description, a.category or cat, a.priority or pri, now()))
    log(c, cur.lastrowid, a.actor, "created", f"{a.category or cat}/{a.priority or pri}")
    c.commit(); print(f"Created ticket #{cur.lastrowid}  ({a.category or cat}, {a.priority or pri})")

def cmd_list(a):
    q, args = "SELECT id,priority,status,category,customer,subject FROM tickets WHERE 1=1", []
    if a.status: q += " AND status=?"; args.append(a.status)
    if a.priority: q += " AND priority=?"; args.append(a.priority)
    reports.table(conn().execute(q + " ORDER BY priority, id", args).fetchall(),
                  ["id", "priority", "status", "category", "customer", "subject"])

def cmd_show(a):
    c = conn(); t = get(c, a.id)
    print(f"#{t['id']}  [{t['priority']}] {t['status']}  {t['category']}  assignee: {t['assignee'] or '-'}")
    print(f"{t['customer']} / {t['product']}\n{t['subject']}\n{t['description']}\n\nHistory:")
    for e in c.execute("SELECT * FROM ticket_events WHERE ticket_id=? ORDER BY id", (a.id,)):
        note = (e["note"] or "").replace("\n", " ")[:110]
        print(f"  {e['ts']}  {e['actor']:<7} {e['event']:<12} {note}")

def cmd_assign(a):
    c = conn(); get(c, a.id)
    c.execute("UPDATE tickets SET assignee=? WHERE id=?", (a.name, a.id)); log(c, a.id, a.actor, "assigned", a.name); c.commit()
    print(f"#{a.id} assigned to {a.name}")

def move(c, tid, new, actor, note):
    t = get(c, tid)
    if new not in TRANSITIONS[t["status"]]:
        sys.exit(f"Not allowed: {t['status']} -> {new}. Allowed: {', '.join(sorted(TRANSITIONS[t['status']])) or 'none'}")
    sets, args = "status=?", [new]
    if new == "Escalated": sets += ", escalated=1"
    if new == "Resolved": sets += ", resolved_at=?"; args.append(now())
    if new == "In Progress" and t["status"] == "Resolved": sets += ", resolved_at=NULL"
    c.execute(f"UPDATE tickets SET {sets} WHERE id=?", args + [tid])
    log(c, tid, actor, new.lower().replace(" ", "_"), note); c.commit()
    print(f"#{tid}: {t['status']} -> {new}")

def cmd_move(a):
    move(conn(), a.id, a.status, a.actor, a.note or "")

def cmd_escalate(a):
    move(conn(), a.id, "Escalated", a.actor, a.note)

def cmd_resolve(a):
    move(conn(), a.id, "Resolved", a.actor, a.note)

def cmd_triage(a):
    c = conn(); t = get(c, a.id)
    cat, pri, src = ai.classify(t["subject"], t["description"])
    c.execute("UPDATE tickets SET category=?, priority=? WHERE id=?", (cat, pri, a.id))
    log(c, a.id, "triage", "classified", f"{cat}/{pri} (by {src})")
    hits = kb.search(f"{t['subject']} {t['description']}")
    draft, dsrc = ai.draft_reply(t, hits)
    log(c, a.id, "triage", "draft_reply", draft); c.commit()
    print(f"Classified by {src}: {cat} / {pri}")
    print("KB matches: " + ", ".join(f"{d['id']} ({s:.2f})" for s, d in hits))
    print(f"\n--- DRAFT reply ({dsrc}) - review and edit before sending ---\n{draft}")

def cmd_demo(a):
    from demo_data import DEMO
    init_db(); c = conn()
    if c.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]: sys.exit("Database already has tickets. Delete ticket.db to reseed.")
    random.seed(11); people = ["Asha", "Rohan", "Meera"]
    spans = {"P1": (1, 8), "P2": (2, 14), "P3": (4, 40), "P4": (10, 100)}
    plan = ["Closed", "Resolved", "Closed", "In Progress", "Escalated", "Resolved", "New"]
    base = datetime.now(timezone.utc)
    for i, (cust, prod, subj, desc, cat, pri) in enumerate(DEMO):
        status = plan[i % len(plan)]
        created = base - timedelta(hours=random.uniform(30, 600))
        f = lambda d: d.strftime("%Y-%m-%d %H:%M:%S")
        esc = 1 if status == "Escalated" or random.random() < 0.2 else 0
        resolved = created + timedelta(hours=random.uniform(*spans[pri])) if status in ("Resolved", "Closed") else None
        who = random.choice(people)
        cur = c.execute("INSERT INTO tickets(customer,product,subject,description,category,priority,status,assignee,escalated,created_at,resolved_at) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?)", (cust, prod, subj, desc, cat, pri, status, None if status == "New" else who,
                        esc, f(created), f(resolved) if resolved else None))
        tid = cur.lastrowid
        log(c, tid, "customer", "created", f"{cat}/{pri}", f(created))
        if status != "New": log(c, tid, who, "in_progress", "", f(created + timedelta(minutes=random.randint(10, 90))))
        if esc: log(c, tid, who, "escalated", "Needs senior review", f(created + timedelta(hours=1)))
        if resolved: log(c, tid, who, "resolved", "Fix applied and confirmed", f(resolved))
    c.commit(); print(f"Loaded {len(DEMO)} demo tickets.")

def cmd_report(a):
    reports.run(a.name)

def main():
    p = argparse.ArgumentParser(description="Ticket and incident tracker")
    p.add_argument("--actor", default="agent", help="who is making the change (default: agent)")
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("init").set_defaults(f=cmd_init)
    s.add_parser("demo", help="load 21 sample tickets").set_defaults(f=cmd_demo)
    x = s.add_parser("create")
    for k in ("customer", "product", "subject", "description"): x.add_argument(k)
    x.add_argument("--category"); x.add_argument("--priority", choices=ai.PRIORITIES); x.set_defaults(f=cmd_create)
    x = s.add_parser("list"); x.add_argument("--status"); x.add_argument("--priority"); x.set_defaults(f=cmd_list)
    x = s.add_parser("show"); x.add_argument("id", type=int); x.set_defaults(f=cmd_show)
    x = s.add_parser("assign"); x.add_argument("id", type=int); x.add_argument("name"); x.set_defaults(f=cmd_assign)
    x = s.add_parser("move"); x.add_argument("id", type=int); x.add_argument("status", choices=list(TRANSITIONS)); x.add_argument("--note"); x.set_defaults(f=cmd_move)
    x = s.add_parser("escalate"); x.add_argument("id", type=int); x.add_argument("--note", required=True); x.set_defaults(f=cmd_escalate)
    x = s.add_parser("resolve"); x.add_argument("id", type=int); x.add_argument("--note", required=True); x.set_defaults(f=cmd_resolve)
    x = s.add_parser("triage", help="classify + KB suggestions + draft reply"); x.add_argument("id", type=int); x.set_defaults(f=cmd_triage)
    x = s.add_parser("report"); x.add_argument("name", choices=list(reports.QUERIES) + ["all"]); x.set_defaults(f=cmd_report)
    a = p.parse_args(); init_db(); a.f(a)

if __name__ == "__main__":
    main()
