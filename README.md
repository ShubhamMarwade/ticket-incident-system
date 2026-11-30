# Ticket & Incident Tracker

A command-line tool for logging support tickets and following them from the first report to resolution.
Everything is stored in SQLite, the reports are plain SQL, and an optional AI step (Groq) classifies a new ticket and
drafts a first reply based on a small knowledge base of verified SQL fixes.

I built it to understand how an incident actually moves through a team: who owns it, when it gets escalated, how long
it sat open, and which problems keep coming back. I wanted every status change to leave a trace, so the history of a
ticket can always be read afterwards.

## Table of contents
- [Features](#features)
- [Project structure](#project-structure)
- [Setup](#setup)
- [Quick tour](#quick-tour)
- [Ticket lifecycle](#ticket-lifecycle)
- [Database design](#database-design)
- [Reports](#reports)
- [AI triage](#ai-triage)
- [Evaluation](#evaluation)
- [Limitations](#limitations)
- [Ideas for later](#ideas-for-later)

## Features
- Create, assign, list and inspect tickets
- Strict lifecycle: New, In Progress, Escalated, Resolved, Closed (invalid jumps are rejected)
- Escalation and resolution both require a written note
- Full audit trail: every action is stored in `ticket_events` with a time and who did it
- Six SQL reports: status, open by priority, resolution time, SLA breaches, repeat issues, escalation rate
- AI triage: suggested category and priority, matching knowledge base articles, and a draft reply for a person to review
- Works without an API key (rule-based classifier and a template reply are used instead)
- Standard library only, nothing to install

## Project structure

```
ticket-incident-system/
├── tickets.py       # command-line interface and ticket workflow
├── db.py            # schema, connection, event logging
├── reports.py       # the SQL reports
├── ai.py            # rule-based classifier + Groq calls
├── kb.py            # search over the knowledge base
├── kb/index.json    # articles (exported from my SQL Troubleshooting KB project)
├── demo_data.py     # 21 sample tickets with my manual labels
├── evaluate.py      # classifier accuracy check
├── .env.example     # template for the API key
└── .gitignore       # keeps .env and ticket.db out of git
```

## Setup

Python 3.9 or newer.

```bash
git clone https://github.com/ShubhamMarwade/ticket-incident-system
cd ticket-incident-system
python tickets.py init
python tickets.py demo        # optional: load 21 sample tickets
```

For AI mode:

```bash
cp .env.example .env          # on Windows: copy .env.example .env
```

Put your Groq key in `.env`:

```
GROQ_API_KEY=your_key_here
GROQ_MODEL=openai/gpt-oss-120b
```

Groq retires models now and then. If the AI step prints an HTTP 400/404 error, pick a current model from
console.groq.com/docs/models and change `GROQ_MODEL`. The tool keeps working in the meantime using the fallbacks.

## Quick tour

Ticket numbers below assume you loaded the demo data (21 tickets), so the first ticket you create is #22.
Without the demo it will be #1, so use that number instead. Each command goes on one line. The `\` line break
that works in Linux/macOS shells does not work in Windows PowerShell and would be read as part of the description.

```bash
python tickets.py create "Zenith" "Billing App" "Report totals look doubled" "After joining the addresses table the revenue sum is double what it should be."
python tickets.py triage 22
python tickets.py assign 22 Asha
python tickets.py move 22 "In Progress"
python tickets.py escalate 22 --note "Needs senior DB review"
python tickets.py resolve 22 --note "Removed fan-out join, confirmed with customer"
python tickets.py show 22
python tickets.py list --status Escalated
python tickets.py report all
```

To start over, delete `ticket.db` (`del ticket.db` on Windows, `rm ticket.db` elsewhere) and run `init` again.

`triage` output (real run, no API key, so the template reply was used):

```
Classified by rules: Data Quality / P2
KB matches: KB-001 (0.44), KB-004 (0.22), KB-008 (0.09)

--- DRAFT reply (template) - review and edit before sending ---
Hi Zenith,

Thanks for reporting this. This looks similar to a known issue: Totals are inflated after joining a second
one-to-many table [KB-001].
Likely cause: Join fan-out: each order row is repeated once per matching address row, so SUM counts it multiple times.
```

`show` prints the full history:

```
2026-11-30 08:13:20  agent   created      Data Quality/P2
2026-11-30 08:13:20  triage  classified   Data Quality/P2 (by rules)
2026-11-30 08:13:20  agent   assigned     Asha
2026-11-30 08:13:20  agent   escalated    Needs senior DB review
2026-11-30 08:13:20  agent   resolved     Removed fan-out join, confirmed with customer
```

Use `--actor yourname` before the command to record who made a change, for example `python tickets.py --actor Meera resolve 4 --note "..."`.

## Ticket lifecycle

```
New -> In Progress -> Resolved -> Closed
 |         |   ^         |
 v         v   |         v
Escalated -+---+     (reopen to In Progress)
```

| From | Allowed next |
|------|--------------|
| New | In Progress, Escalated |
| In Progress | Escalated, Resolved |
| Escalated | In Progress, Resolved |
| Resolved | Closed, In Progress (reopen) |
| Closed | nothing |

Trying `move 22 Closed` on a new ticket gives: `Not allowed: New -> Closed. Allowed: Escalated, In Progress`.
Once a ticket has been escalated, the `escalated` flag stays set, so the escalation rate report is still right after the
ticket is resolved. Reopening a resolved ticket clears `resolved_at`.

## Database design

```
tickets(id, customer, product, subject, description, category, priority, status,
        assignee, escalated, created_at, resolved_at)

ticket_events(id, ticket_id -> tickets.id, ts, actor, event, note)
```

- `priority` and `status` have CHECK constraints, so bad values cannot be stored
- foreign keys are switched on for every connection
- indexes on `tickets.status` and `ticket_events.ticket_id`
- times are stored in UTC as `YYYY-MM-DD HH:MM:SS`, so SQLite's `julianday()` can do the maths

## Reports

`python tickets.py report <name>` where name is `status`, `open`, `resolution`, `sla`, `repeat`, `escalation` or `all`.

| Report | What it shows |
|--------|---------------|
| status | ticket count per status |
| open | open tickets by priority |
| resolution | average hours to resolve, per category |
| sla | tickets over target (P1 4h, P2 8h, P3 24h, P4 72h); open tickets are measured up to now |
| repeat | same customer and category more than once, which hints at an unsolved root cause |
| escalation | share of tickets escalated, per category |

Sample (from the demo data):

```
Escalation rate by category
  category           total  escalated  pct
  Application Error  3      2          67.0
  Access             4      2          50.0
  Connectivity       3      1          33.0

Repeat issues (same customer and category)
  customer   category      tickets
  Acme Corp  Connectivity  2
  Globex     Data Quality  2
```

The SLA targets are numbers I picked for the demo. Change the `SLA` CASE expression in `reports.py` to match any real policy.

## AI triage

`triage <id>` does three things:

1. Classifies the ticket (category and priority). With a key, Groq is asked for JSON and the answer is checked against
   the allowed values. If it fails or returns something invalid, the keyword rules are used instead.
2. Searches the knowledge base for similar problems (TF-IDF, same approach as my SQL Troubleshooting KB project).
3. Writes a draft reply. The prompt tells the model to use only the matched articles and to cite their IDs. If nothing
   matches well, the draft just asks the customer for the error message, time and steps to reproduce, instead of
   guessing.

The draft is stored in the ticket history but never sent anywhere. A person reads and edits it first. That is on
purpose: the AI suggests, the engineer decides.

## Evaluation

`python evaluate.py` compares the classifier with my manual labels for the 21 demo tickets.

```
rule-based   category 21/21 = 100%   priority 20/21 = 95%
```

That number means very little. I wrote the keywords while looking at those same tickets, so it is tuned to them. When I
tried the rules on 8 new tickets I had not looked at before, I got:

```
Unseen: category 5/8, priority 7/8
```

It missed "Page loads sluggishly" (no keyword for "sluggish"), "Numbers don't add up", and a few others. The honest
summary is that the rules cover obvious wording and break on paraphrases, which is the reason to have the AI option.
If you add a key, `evaluate.py` also scores the Groq classifier on the same labels. The sample is small, so treat any
percentage as a rough indication.

## Limitations

- Command line only, and one user at a time (SQLite, no login or roles)
- The keyword classifier fails on unusual wording; the AI classifier needs internet and a key
- The knowledge base only covers 10 SQL problems, so most real tickets will get the generic "we are investigating" reply
- SLA is measured in plain elapsed hours with no working-hours calendar
- No email or chat integration; replies are drafts only

## Ideas for later

- A small web interface (Flask) on top of the same functions
- Pull the AI category and priority suggestions into a "needs review" queue
- Business-hours SLA calculation
- Import tickets from CSV
- More knowledge base articles, and embeddings for better matching
