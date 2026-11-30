import os, sqlite3
from datetime import datetime, timezone

DB = os.environ.get("TICKET_DB", "ticket.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  customer TEXT NOT NULL, product TEXT NOT NULL,
  subject TEXT NOT NULL, description TEXT NOT NULL,
  category TEXT NOT NULL DEFAULT 'Unclassified',
  priority TEXT NOT NULL DEFAULT 'P3' CHECK(priority IN ('P1','P2','P3','P4')),
  status TEXT NOT NULL DEFAULT 'New' CHECK(status IN ('New','In Progress','Escalated','Resolved','Closed')),
  assignee TEXT, escalated INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, resolved_at TEXT
);
CREATE TABLE IF NOT EXISTS ticket_events(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ticket_id INTEGER NOT NULL REFERENCES tickets(id),
  ts TEXT NOT NULL, actor TEXT NOT NULL, event TEXT NOT NULL, note TEXT
);
CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status);
CREATE INDEX IF NOT EXISTS idx_events_ticket ON ticket_events(ticket_id);
"""

def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def init_db():
    c = conn(); c.executescript(SCHEMA); c.commit(); c.close()

def log(c, tid, actor, event, note="", ts=None):
    c.execute("INSERT INTO ticket_events(ticket_id,ts,actor,event,note) VALUES(?,?,?,?,?)",
              (tid, ts or now(), actor, event, note))
