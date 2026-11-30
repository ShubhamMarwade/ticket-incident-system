from db import conn

SLA = "CASE priority WHEN 'P1' THEN 4 WHEN 'P2' THEN 8 WHEN 'P3' THEN 24 ELSE 72 END"

QUERIES = {
 "status": ("Tickets by status", "SELECT status, COUNT(*) AS tickets FROM tickets GROUP BY status ORDER BY tickets DESC"),
 "open": ("Open tickets by priority", "SELECT priority, COUNT(*) AS open_tickets FROM tickets WHERE status NOT IN ('Resolved','Closed') GROUP BY priority ORDER BY priority"),
 "resolution": ("Average resolution time (hours) by category",
   "SELECT category, COUNT(*) AS resolved, ROUND(AVG((julianday(resolved_at)-julianday(created_at))*24),1) AS avg_hours "
   "FROM tickets WHERE resolved_at IS NOT NULL GROUP BY category ORDER BY avg_hours DESC"),
 "sla": ("SLA breaches (target: P1 4h, P2 8h, P3 24h, P4 72h)",
   f"SELECT id, priority, status, ROUND(hrs,1) AS hours, sla AS target FROM (SELECT id, priority, status, "
   f"(julianday(COALESCE(resolved_at, datetime('now')))-julianday(created_at))*24 AS hrs, {SLA} AS sla FROM tickets) "
   "WHERE hrs > sla ORDER BY hrs - sla DESC LIMIT 10"),
 "repeat": ("Repeat issues (same customer and category)",
   "SELECT customer, category, COUNT(*) AS tickets FROM tickets GROUP BY customer, category HAVING COUNT(*) > 1 ORDER BY tickets DESC"),
 "escalation": ("Escalation rate by category",
   "SELECT category, COUNT(*) AS total, SUM(escalated) AS escalated, ROUND(100.0*SUM(escalated)/COUNT(*),0) AS pct FROM tickets GROUP BY category ORDER BY pct DESC"),
}

def table(rows, headers):
    if not rows: print("  (no rows)"); return
    data = [[str(r[h]) for h in headers] for r in rows]
    w = [max(len(h), *(len(r[i]) for r in data)) for i, h in enumerate(headers)]
    print("  " + "  ".join(h.ljust(w[i]) for i, h in enumerate(headers)))
    print("  " + "  ".join("-" * x for x in w))
    for r in data: print("  " + "  ".join(c.ljust(w[i]) for i, c in enumerate(r)))

def run(name):
    c = conn()
    for n in (QUERIES if name == "all" else [name]):
        title, sql = QUERIES[n]
        print(f"\n{title}")
        cur = c.execute(sql); table(cur.fetchall(), [d[0] for d in cur.description])
