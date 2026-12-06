# Sports Card Collection Tracker

CSE 412 (Database Management), Fall 2026, Project Phase 03
Group: Casey Boudreau, Curren Gentry, Tyler Woodburn

A web application that lets sports card collectors track the physical cards they own. Users can log in, add cards to their collection (with serial number, condition, notes and an optional professional grade), search and filter their collection, edit or re-grade cards, and remove cards without deleting the card from the shared catalog.

## Technology stack

| Layer      | Technology |
|------------|------------|
| Database   | PostgreSQL 14+ with the `pgcrypto` extension (bcrypt password hashing) |
| Back end   | Python 3.10+, Flask 3, psycopg 3 (parameterized SQL, no ORM) |
| Front end  | HTML, CSS and JavaScript, rendered with Jinja templates |

## Project structure

```
sports-card-tracker/
├── app.py                  Flask app: routes and all SQL queries
├── requirements.txt
├── database/
│   ├── 00_run_all.sql      Rebuilds the database (runs 01 + 02)
│   ├── 01_schema.sql       Tables, constraints, trigger, indexes
│   ├── 02_seed_data.sql    Seed data (\copy from CSV + INSERTs)
│   └── data/               teams.csv, players.csv, cards.csv
├── templates/              Jinja HTML pages
└── static/style.css
```

## Setup instructions

1. **Install PostgreSQL** (macOS: `brew install postgresql@16 && brew services start postgresql@16`).

2. **Create and load the database.** Run these from the `database` folder so the CSV paths resolve:
   ```bash
   cd database
   createdb cardtracker
   psql -d cardtracker -f 00_run_all.sql
   cd ..
   ```
   Running `00_run_all.sql` again resets the database to the original seed data.

3. **Install the Python dependencies:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

4. **Run the app:**
   ```bash
   python app.py
   ```
   Then open http://localhost:5000.

   By default the app connects to the local database `cardtracker`. To use a different database, set `DATABASE_URL` first, for example:
   `export DATABASE_URL="postgresql://user:password@localhost:5432/cardtracker"`.
   Set `PORT` to use a port other than 5000 (on macOS, AirPlay Receiver sometimes takes port 5000).

## Test accounts

Every seed account uses the password **`password123`**.

| Name           | Email              |
|----------------|--------------------|
| Casey Boudreau | casey@example.com  |
| Curren Gentry  | curren@example.com |
| Tyler Woodburn | tyler@example.com  |
| Demo Collector | demo@example.com   |

You can also create a new account on the Register page.

## Features

| Feature | Description | SQL |
|---|---|---|
| Register / log in | Create an account and sign in. Passwords are hashed with bcrypt by `pgcrypto` and checked with `crypt()`. | INSERT, SELECT |
| My Collection | Lists the user's cards: player, team, product, card number, type, parallel, serial (e.g. 27/50), condition and grade. Ungraded cards show as "Raw". | 7-table JOIN, LEFT JOIN grade |
| Collection summary | Totals for cards, graded, numbered, unique players and rarest print run. | Aggregates with `COUNT ... FILTER` |
| Search and filter | Filter by player name, sport, team, set, year, card type, parallel, numbered or not, grading company or raw, and minimum grade. Sort by date, player, year, grade or rarity. | Dynamic WHERE built from parameters |
| Add a card | Choose a set, then a card, then a parallel (the dropdowns load from the database). Enter serial number, condition and notes, plus an optional grade. The card and its grade are saved in one transaction. | INSERT collection_card + grade |
| Edit a card | Change serial number, condition and notes. | UPDATE collection_card |
| Grade a card | Add, change or remove a professional grade (PSA, BGS, SGC, CGC). | INSERT ... ON CONFLICT DO UPDATE, DELETE grade |
| Remove a card | Deletes only the user's copy. Its grade is removed by `ON DELETE CASCADE`, and the card stays in the catalog. | DELETE collection_card |
| Card catalog | Browse every checklist card with its available parallels and how many copies you own. "Add to mine" opens the Add form with that card selected. | GROUP BY + `string_agg` |
| Add catalog card | Add a new checklist card (optionally with a new player) and choose which parallels it comes in. | INSERT player, card, card_parallel |
| Leaderboard | Collection summary for every user, plus numbered rookie cards graded 9 or higher. | GROUP BY, multi-table JOIN |

### Database rules the app enforces

The app shows the database's own errors as messages, so these rules are easy to demonstrate:

- **Serial number above the print run:** blocked by the `trg_check_serial_number` trigger. Example: adding a Blue Prizm numbered 250/199.
- **Missing serial number on a numbered parallel**, or a serial number on an unnumbered parallel: blocked by the same trigger.
- **Two people owning the same numbered copy** (e.g. two 27/50s): blocked by the `UNIQUE (card_parallel_id, serial_number)` constraint.
- **Invalid grade** (e.g. 9.3): blocked by `CHECK`, and the whole add is rolled back so no half-saved card remains.
- **Duplicate email or certification number, or a card number already used in the set:** blocked by `UNIQUE` constraints.
- **Ownership:** every UPDATE and DELETE also checks `user_id`, so users can only change their own cards.
