"""
Sports Card Collection Tracker -- CSE 412 Project Phase 03
Group: Casey Boudreau, Curren Gentry, Tyler Woodburn

Flask web app on top of the PostgreSQL database from Phase 02.
Every query is parameterized (psycopg %s placeholders) to prevent SQL injection.
"""
import os
from functools import wraps

import psycopg
from psycopg.rows import dict_row
from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-change-me")
DATABASE_URL = os.environ.get("DATABASE_URL", "dbname=cardtracker")

CONDITIONS = ["Gem Mint", "Mint", "Near Mint", "Excellent", "Very Good", "Good", "Fair", "Poor"]
CARD_TYPES = ["Base", "Rookie", "Insert", "Autograph", "Relic", "Short Print", "Other"]
GRADING_COMPANIES = ["PSA", "BGS", "SGC", "CGC"]
SPORTS = ["Baseball", "Basketball", "Football", "Hockey", "Soccer"]


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------
def get_db():
    if "db" not in g:
        g.db = psycopg.connect(DATABASE_URL, row_factory=dict_row)
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query(sql, params=(), one=False):
    with get_db().cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall() if cur.description else []
    return (rows[0] if rows else None) if one else rows


def execute(sql, params=()):
    """Run a write statement and commit. Returns the RETURNING row if there is one."""
    db = get_db()
    with db.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone() if cur.description else None
    db.commit()
    return row


def db_error_message(err):
    """Turn a PostgreSQL error (CHECK, UNIQUE, trigger...) into a readable message."""
    get_db().rollback()
    diag = getattr(err, "diag", None)
    msg = (diag.message_primary if diag and diag.message_primary else str(err)).strip()
    constraint = diag.constraint_name if diag else None
    friendly = {
        "uq_serial_copy": "Someone already owns that serial number for this card/parallel.",
        "uq_cert": "That certification number is already registered with this grading company.",
        "app_user_email_key": "An account with that email already exists.",
        "chk_user_email": "Please enter a valid email address.",
        "uq_card_number_in_set": "That card number already exists in this set.",
        "chk_grade_value": "Grade must be between 1 and 10 in steps of 0.5.",
    }
    return friendly.get(constraint, msg)


def blank_to_none(value):
    value = (value or "").strip()
    return value or None


# ---------------------------------------------------------------------------
# Authentication (passwords checked with pgcrypto's bcrypt crypt())
# ---------------------------------------------------------------------------
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


@app.route("/")
def index():
    return redirect(url_for("collection") if "user_id" in session else url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = query(
            """SELECT user_id, name FROM app_user
                WHERE lower(email) = %s AND password_hash = crypt(%s, password_hash)""",
            (email, password), one=True)
        if user:
            session.clear()
            session["user_id"] = user["user_id"]
            session["name"] = user["name"]
            flash(f"Welcome back, {user['name']}!", "success")
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("collection"))
        flash("Invalid email or password.", "error")
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or not email or len(password) < 6:
            flash("Name, email and a password of at least 6 characters are required.", "error")
            return render_template("register.html")
        try:
            user = execute(
                """INSERT INTO app_user (name, email, password_hash)
                   VALUES (%s, %s, crypt(%s, gen_salt('bf')))
                   RETURNING user_id, name""",
                (name, email, password))
        except psycopg.Error as err:
            flash(db_error_message(err), "error")
            return render_template("register.html")
        session.clear()
        session["user_id"] = user["user_id"]
        session["name"] = user["name"]
        flash("Account created. Start adding cards to your collection!", "success")
        return redirect(url_for("collection"))
    return render_template("register.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# My Collection: summary + search/filter (SELECT)
# ---------------------------------------------------------------------------
COLLECTION_SELECT = """
SELECT cc.collection_card_id                       AS id,
       pl.first_name || ' ' || pl.last_name        AS player,
       pl.sport,
       t.city || ' ' || t.team_name                AS team,
       s.year, s.set_name, s.manufacturer,
       c.card_id, c.card_number, c.card_type,
       p.parallel_name, p.color, p.is_numbered, p.print_run,
       cc.serial_number, cc.card_condition, cc.date_added, cc.notes,
       g.grading_company, g.grade_value, g.certification_number, g.grade_date
FROM collection_card cc
JOIN card_parallel cp ON cp.card_parallel_id = cc.card_parallel_id
JOIN card c           ON c.card_id     = cp.card_id
JOIN parallel p       ON p.parallel_id = cp.parallel_id
JOIN player pl        ON pl.player_id  = c.player_id
JOIN team t           ON t.team_id     = c.team_id
JOIN card_set s       ON s.set_id      = c.set_id
LEFT JOIN grade g     ON g.collection_card_id = cc.collection_card_id
"""

SORTS = {
    "recent": "cc.date_added DESC, cc.collection_card_id DESC",
    "player": "pl.last_name, pl.first_name",
    "year": "s.year DESC, s.set_name, c.card_number",
    "grade": "g.grade_value DESC NULLS LAST",
    "rarity": "p.print_run ASC NULLS LAST",
}


@app.route("/collection")
@login_required
def collection():
    uid = session["user_id"]
    f = request.args
    where, params = ["cc.user_id = %s"], [uid]

    if f.get("q"):
        where.append("(pl.first_name || ' ' || pl.last_name) ILIKE %s")
        params.append(f"%{f['q'].strip()}%")
    for field, column in (("team_id", "t.team_id"), ("set_id", "s.set_id"),
                          ("parallel_id", "p.parallel_id"), ("year", "s.year")):
        if f.get(field, "").isdigit():
            where.append(f"{column} = %s")
            params.append(int(f[field]))
    if f.get("sport") in SPORTS:
        where.append("pl.sport = %s")
        params.append(f["sport"])
    if f.get("card_type") in CARD_TYPES:
        where.append("c.card_type = %s")
        params.append(f["card_type"])
    if f.get("numbered") == "yes":
        where.append("p.is_numbered")
    elif f.get("numbered") == "no":
        where.append("NOT p.is_numbered")
    if f.get("grading") == "raw":
        where.append("g.grade_id IS NULL")
    elif f.get("grading") == "graded":
        where.append("g.grade_id IS NOT NULL")
    elif f.get("grading") in GRADING_COMPANIES:
        where.append("g.grading_company = %s")
        params.append(f["grading"])
    try:
        min_grade = float(f.get("min_grade", ""))
        where.append("g.grade_value >= %s")
        params.append(min_grade)
    except ValueError:
        pass

    order = SORTS.get(f.get("sort"), SORTS["recent"])
    cards = query(f"{COLLECTION_SELECT} WHERE {' AND '.join(where)} ORDER BY {order}", params)

    stats = query(
        """SELECT COUNT(cc.collection_card_id)                  AS total_cards,
                  COUNT(g.grade_id)                             AS graded_cards,
                  COUNT(cc.collection_card_id) FILTER (WHERE p.is_numbered) AS numbered_cards,
                  COUNT(DISTINCT c.player_id)                   AS unique_players,
                  MIN(p.print_run)                              AS rarest_print_run
             FROM collection_card cc
             JOIN card_parallel cp ON cp.card_parallel_id = cc.card_parallel_id
             JOIN card c           ON c.card_id = cp.card_id
             JOIN parallel p       ON p.parallel_id = cp.parallel_id
             LEFT JOIN grade g     ON g.collection_card_id = cc.collection_card_id
            WHERE cc.user_id = %s""", (uid,), one=True)

    return render_template(
        "collection.html", cards=cards, stats=stats, f=f,
        teams=query("SELECT team_id, city || ' ' || team_name AS label FROM team ORDER BY city, team_name"),
        sets=query("SELECT set_id, year || ' ' || set_name || ' (' || sport || ')' AS label FROM card_set ORDER BY year DESC, set_name"),
        parallels=query("SELECT parallel_id, parallel_name FROM parallel ORDER BY parallel_name"),
        years=[r["year"] for r in query("SELECT DISTINCT year FROM card_set ORDER BY year DESC")],
        card_types=CARD_TYPES, companies=GRADING_COMPANIES, sports=SPORTS)


# ---------------------------------------------------------------------------
# Add a card to my collection (INSERT collection_card [+ grade])
# ---------------------------------------------------------------------------
def save_grade(collection_card_id, form):
    """Insert or update the grade row for a collection card (UPSERT on the UNIQUE key)."""
    execute(
        """INSERT INTO grade (collection_card_id, grading_company, grade_value, certification_number, grade_date)
           VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (collection_card_id) DO UPDATE
              SET grading_company      = EXCLUDED.grading_company,
                  grade_value          = EXCLUDED.grade_value,
                  certification_number = EXCLUDED.certification_number,
                  grade_date           = EXCLUDED.grade_date""",
        (collection_card_id, form["grading_company"], form["grade_value"],
         form["certification_number"].strip(), form["grade_date"]))


@app.route("/collection/add", methods=["GET", "POST"])
@login_required
def add_card():
    if request.method == "POST":
        form = request.form
        db = get_db()
        try:
            with db.cursor() as cur:   # one transaction: card + optional grade
                cur.execute(
                    """INSERT INTO collection_card (user_id, card_parallel_id, serial_number, card_condition, notes)
                       VALUES (%s, %s, %s, %s, %s)
                       RETURNING collection_card_id""",
                    (session["user_id"], form.get("card_parallel_id"),
                     blank_to_none(form.get("serial_number")),
                     form.get("card_condition", "Near Mint"), blank_to_none(form.get("notes"))))
                new_id = cur.fetchone()["collection_card_id"]
                if form.get("is_graded"):
                    cur.execute(
                        """INSERT INTO grade (collection_card_id, grading_company, grade_value,
                                              certification_number, grade_date)
                           VALUES (%s, %s, %s, %s, %s)""",
                        (new_id, form["grading_company"], form["grade_value"],
                         form["certification_number"].strip(), form["grade_date"]))
            db.commit()
        except (psycopg.Error, KeyError) as err:
            flash(db_error_message(err) if isinstance(err, psycopg.Error) else "Missing grade details.", "error")
            return render_template("add_card.html", **add_form_context(form))
        flash("Card added to your collection.", "success")
        return redirect(url_for("collection"))
    return render_template("add_card.html", **add_form_context(request.args))


def add_form_context(values):
    return dict(
        values=values,
        sets=query("SELECT set_id, year || ' ' || set_name || ' (' || sport || ')' AS label FROM card_set ORDER BY year DESC, set_name"),
        conditions=CONDITIONS, companies=GRADING_COMPANIES)


@app.route("/api/sets/<int:set_id>/cards")
@login_required
def api_set_cards(set_id):
    return jsonify(query(
        """SELECT c.card_id, '#' || c.card_number || ' ' || pl.first_name || ' ' || pl.last_name
                  || CASE WHEN c.card_type <> 'Base' THEN ' (' || c.card_type || ')' ELSE '' END AS label
             FROM card c JOIN player pl ON pl.player_id = c.player_id
            WHERE c.set_id = %s
            ORDER BY NULLIF(regexp_replace(c.card_number, '\\D', '', 'g'), '')::INT NULLS LAST, c.card_number""",
        (set_id,)))


@app.route("/api/cards/<int:card_id>/parallels")
@login_required
def api_card_parallels(card_id):
    return jsonify(query(
        """SELECT cp.card_parallel_id, p.parallel_name, p.is_numbered, p.print_run,
                  (SELECT COUNT(*) FROM collection_card cc WHERE cc.card_parallel_id = cp.card_parallel_id) AS copies_tracked
             FROM card_parallel cp JOIN parallel p ON p.parallel_id = cp.parallel_id
            WHERE cp.card_id = %s
            ORDER BY p.is_numbered, p.print_run DESC NULLS FIRST""",
        (card_id,)))


# ---------------------------------------------------------------------------
# Edit a card in my collection (UPDATE collection_card, UPSERT/DELETE grade)
# ---------------------------------------------------------------------------
def get_owned_card(cc_id):
    card = query(f"{COLLECTION_SELECT} WHERE cc.collection_card_id = %s AND cc.user_id = %s",
                 (cc_id, session["user_id"]), one=True)
    if card is None:
        abort(404)
    return card


@app.route("/collection/<int:cc_id>/edit", methods=["GET", "POST"])
@login_required
def edit_card(cc_id):
    card = get_owned_card(cc_id)
    if request.method == "POST":
        form = request.form
        try:
            execute(
                """UPDATE collection_card
                      SET serial_number = %s, card_condition = %s, notes = %s
                    WHERE collection_card_id = %s AND user_id = %s""",
                (blank_to_none(form.get("serial_number")), form.get("card_condition"),
                 blank_to_none(form.get("notes")), cc_id, session["user_id"]))
            flash("Card details updated.", "success")
            return redirect(url_for("edit_card", cc_id=cc_id))
        except psycopg.Error as err:
            flash(db_error_message(err), "error")
    return render_template("edit_card.html", card=card, conditions=CONDITIONS,
                           companies=GRADING_COMPANIES)


@app.route("/collection/<int:cc_id>/grade", methods=["POST"])
@login_required
def update_grade(cc_id):
    get_owned_card(cc_id)
    try:
        save_grade(cc_id, request.form)
        flash("Grade saved.", "success")
    except psycopg.Error as err:
        flash(db_error_message(err), "error")
    except KeyError:
        flash("Please fill in every grade field.", "error")
    return redirect(url_for("edit_card", cc_id=cc_id))


@app.route("/collection/<int:cc_id>/grade/delete", methods=["POST"])
@login_required
def delete_grade(cc_id):
    get_owned_card(cc_id)
    execute("DELETE FROM grade WHERE collection_card_id = %s", (cc_id,))
    flash("Grade removed; the card is now raw.", "success")
    return redirect(url_for("edit_card", cc_id=cc_id))


# ---------------------------------------------------------------------------
# Remove a card from my collection (DELETE collection_card; grade cascades)
# The checklist card in `card` is NOT deleted.
# ---------------------------------------------------------------------------
@app.route("/collection/<int:cc_id>/delete", methods=["POST"])
@login_required
def delete_card(cc_id):
    deleted = execute(
        "DELETE FROM collection_card WHERE collection_card_id = %s AND user_id = %s RETURNING collection_card_id",
        (cc_id, session["user_id"]))
    flash("Card removed from your collection." if deleted else "Card not found.",
          "success" if deleted else "error")
    return redirect(url_for("collection"))


# ---------------------------------------------------------------------------
# Card catalog: browse every checklist card in the database
# ---------------------------------------------------------------------------
@app.route("/catalog")
@login_required
def catalog():
    f = request.args
    where, params = ["TRUE"], [session["user_id"]]
    if f.get("q"):
        where.append("(pl.first_name || ' ' || pl.last_name || ' ' || t.city || ' ' || t.team_name) ILIKE %s")
        params.append(f"%{f['q'].strip()}%")
    if f.get("set_id", "").isdigit():
        where.append("s.set_id = %s")
        params.append(int(f["set_id"]))
    if f.get("sport") in SPORTS:
        where.append("s.sport = %s")
        params.append(f["sport"])
    cards = query(
        f"""SELECT c.card_id, c.card_number, c.card_type,
                   pl.first_name || ' ' || pl.last_name AS player, pl.position,
                   t.city || ' ' || t.team_name         AS team,
                   s.set_id, s.year, s.set_name, s.manufacturer, s.sport,
                   string_agg(p.parallel_name || CASE WHEN p.is_numbered THEN ' /' || p.print_run ELSE '' END,
                              ', ' ORDER BY p.is_numbered, p.print_run DESC NULLS FIRST) AS parallels,
                   COUNT(cc.collection_card_id) FILTER (WHERE cc.user_id = %s) AS owned
              FROM card c
              JOIN player pl   ON pl.player_id = c.player_id
              JOIN team t      ON t.team_id    = c.team_id
              JOIN card_set s  ON s.set_id     = c.set_id
              LEFT JOIN card_parallel cp   ON cp.card_id = c.card_id
              LEFT JOIN parallel p         ON p.parallel_id = cp.parallel_id
              LEFT JOIN collection_card cc ON cc.card_parallel_id = cp.card_parallel_id
             WHERE {' AND '.join(where)}
             GROUP BY c.card_id, pl.player_id, t.team_id, s.set_id
             ORDER BY s.year DESC, s.set_name, s.sport,
                      NULLIF(regexp_replace(c.card_number, '\\D', '', 'g'), '')::INT NULLS LAST""",
        params)
    return render_template(
        "catalog.html", cards=cards, f=f, sports=SPORTS,
        sets=query("SELECT set_id, year || ' ' || set_name || ' (' || sport || ')' AS label FROM card_set ORDER BY year DESC, set_name"))


@app.route("/catalog/add", methods=["GET", "POST"])
@login_required
def add_catalog_card():
    """INSERT a new checklist card (and optionally a new player) plus its card_parallel rows."""
    form = request.form
    if request.method == "POST":
        db = get_db()
        try:
            with db.cursor() as cur:
                player_id = form.get("player_id")
                if player_id == "new":
                    cur.execute(
                        """INSERT INTO player (first_name, last_name, position, sport)
                           VALUES (%s, %s, %s, %s) RETURNING player_id""",
                        (form["first_name"].strip(), form["last_name"].strip(),
                         blank_to_none(form.get("position")), form["sport"]))
                    player_id = cur.fetchone()["player_id"]
                cur.execute(
                    """INSERT INTO card (card_number, player_id, team_id, set_id, card_type)
                       VALUES (%s, %s, %s, %s, %s) RETURNING card_id""",
                    (form["card_number"].strip(), player_id, form["team_id"],
                     form["set_id"], form["card_type"]))
                card_id = cur.fetchone()["card_id"]
                parallel_ids = set(form.getlist("parallel_ids")) | {"1"}  # Base always exists
                for pid in parallel_ids:
                    cur.execute("INSERT INTO card_parallel (card_id, parallel_id) VALUES (%s, %s)",
                                (card_id, pid))
            db.commit()
        except psycopg.Error as err:
            flash(db_error_message(err), "error")
        except KeyError:
            db.rollback()
            flash("Please fill in every required field.", "error")
        else:
            flash("Card added to the catalog.", "success")
            return redirect(url_for("catalog", set_id=form["set_id"]))
    return render_template(
        "add_catalog_card.html", values=form, card_types=CARD_TYPES, sports=SPORTS,
        players=query("SELECT player_id, last_name || ', ' || first_name || ' (' || sport || ')' AS label FROM player ORDER BY last_name, first_name"),
        teams=query("SELECT team_id, city || ' ' || team_name || ' (' || sport || ')' AS label FROM team ORDER BY sport, city"),
        sets=query("SELECT set_id, year || ' ' || set_name || ' (' || sport || ')' AS label FROM card_set ORDER BY year DESC, set_name"),
        parallels=query("SELECT * FROM parallel WHERE parallel_id <> 1 ORDER BY is_numbered, print_run DESC NULLS FIRST"))


# ---------------------------------------------------------------------------
# Leaderboard: GROUP BY summary across all users (Phase 02 SELECT #3)
# ---------------------------------------------------------------------------
@app.route("/leaderboard")
@login_required
def leaderboard():
    rows = query(
        """SELECT u.name,
                  COUNT(cc.collection_card_id)                          AS total_cards,
                  COUNT(g.grade_id)                                     AS graded_cards,
                  COUNT(cc.collection_card_id) FILTER (WHERE p.is_numbered) AS numbered_cards,
                  COUNT(DISTINCT c.player_id)                           AS unique_players,
                  MIN(p.print_run)                                      AS rarest_print_run
             FROM app_user u
             LEFT JOIN collection_card cc ON cc.user_id = u.user_id
             LEFT JOIN card_parallel cp   ON cp.card_parallel_id = cc.card_parallel_id
             LEFT JOIN card c             ON c.card_id = cp.card_id
             LEFT JOIN parallel p         ON p.parallel_id = cp.parallel_id
             LEFT JOIN grade g            ON g.collection_card_id = cc.collection_card_id
            GROUP BY u.user_id, u.name
            ORDER BY total_cards DESC, u.name""")
    top_graded = query(
        """SELECT u.name AS owner, pl.first_name || ' ' || pl.last_name AS player,
                  s.year, s.set_name, p.parallel_name, p.is_numbered,
                  cc.serial_number, p.print_run, g.grading_company, g.grade_value
             FROM collection_card cc
             JOIN app_user u       ON u.user_id = cc.user_id
             JOIN card_parallel cp ON cp.card_parallel_id = cc.card_parallel_id
             JOIN card c           ON c.card_id = cp.card_id
             JOIN parallel p       ON p.parallel_id = cp.parallel_id
             JOIN player pl        ON pl.player_id = c.player_id
             JOIN card_set s       ON s.set_id = c.set_id
             JOIN grade g          ON g.collection_card_id = cc.collection_card_id
            WHERE c.card_type = 'Rookie' AND p.is_numbered AND g.grade_value >= 9
            ORDER BY g.grade_value DESC, p.print_run ASC""")
    return render_template("leaderboard.html", rows=rows, top_graded=top_graded)


if __name__ == "__main__":
    app.run(debug=True, port=int(os.environ.get("PORT", 5000)))
