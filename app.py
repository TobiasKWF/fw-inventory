import os, sqlite3, hmac, secrets, re
from datetime import datetime, timezone
from functools import wraps
from flask import Flask, g, jsonify, render_template, request, session, redirect, url_for, flash

APP_DIR=os.path.dirname(os.path.abspath(__file__))
DB_PATH=os.environ.get("DATABASE_PATH",os.path.join(APP_DIR,"data","inventory.db"))
DB_DIR=os.path.dirname(DB_PATH) or "."
APP_PASSWORD=os.environ.get("APP_PASSWORD","")
GERAETE_WART_PASSWORD=os.environ.get("GERAETE_WART_PASSWORD","")
LOCATIONS=("HLF-T","HLF-B","TLF16/25","DLK","GWA","Lager")
app=Flask(__name__)
SECRET_KEY=os.environ.get("SECRET_KEY","")
if len(SECRET_KEY)<32 or SECRET_KEY.startswith(("change-this","please-change","HIER_")):
    raise RuntimeError("SECRET_KEY fehlt oder ist unsicher. Bitte einen zufälligen Schlüssel mit mindestens 32 Zeichen setzen.")
app.secret_key=SECRET_KEY
app.config.update(SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE="Lax",SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE","0")=="1",PERMANENT_SESSION_LIFETIME=__import__("datetime").timedelta(hours=8))
os.makedirs(DB_DIR,exist_ok=True)

@app.context_processor
def inject_csrf_token():
    if "_csrf_token" not in session:
        session["_csrf_token"]=secrets.token_urlsafe(32)
    return {"csrf_token":session["_csrf_token"]}

@app.before_request
def protect_post_requests():
    if request.method=="POST":
        expected=session.get("_csrf_token","")
        supplied=request.form.get("csrf_token","") or request.headers.get("X-CSRF-Token","")
        if not expected or not supplied or not hmac.compare_digest(expected,supplied):
            if request.path.startswith("/api/"):
                return jsonify(error="Ungültige oder fehlende Sicherheitskennung. Bitte Seite neu laden."),400
            return "Ungültige oder fehlende Sicherheitskennung.",400

def normalize_barcode(value):
    return re.sub(r"\s+", " ", str(value or "").strip()).upper()

def db():
    if "db" not in g:
        g.db=sqlite3.connect(DB_PATH)
        g.db.row_factory=sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db

@app.teardown_appcontext
def close_db(_error=None):
    conn=g.pop("db",None)
    if conn is not None: conn.close()

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def init_db():
    c=sqlite3.connect(DB_PATH)
    try:
        c.execute("PRAGMA foreign_keys=OFF")
        c.execute("BEGIN IMMEDIATE")
        c.execute("""CREATE TABLE IF NOT EXISTS items(
            id INTEGER PRIMARY KEY AUTOINCREMENT, barcode TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'verfuegbar' CHECK(status IN ('verfuegbar','eingebucht','werkstatt')),
            location TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL)""")
        cols={r[1] for r in c.execute("PRAGMA table_info(items)")}
        if "location" not in cols:
            c.execute("ALTER TABLE items ADD COLUMN location TEXT NOT NULL DEFAULT ''")
        item_sql=c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='items'").fetchone()[0] or ""
        if "'verfuegbar'" not in item_sql or "'werkstatt'" not in item_sql:
            c.execute("""CREATE TABLE items_new(
                id INTEGER PRIMARY KEY AUTOINCREMENT, barcode TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'verfuegbar' CHECK(status IN ('verfuegbar','eingebucht','werkstatt')),
                location TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL)""")
            c.execute("""INSERT INTO items_new(id,barcode,name,description,status,location,updated_at)
                SELECT id,barcode,name,description,
                CASE status WHEN 'ausgebucht' THEN 'werkstatt' WHEN 'eingebucht' THEN 'eingebucht'
                WHEN 'werkstatt' THEN 'werkstatt' ELSE 'verfuegbar' END,
                location,updated_at FROM items""")
            c.execute("DROP TABLE items")
            c.execute("ALTER TABLE items_new RENAME TO items")
        c.execute("""CREATE TABLE IF NOT EXISTS movements(
            id INTEGER PRIMARY KEY AUTOINCREMENT,item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
            action TEXT NOT NULL CHECK(action IN ('verfuegbar','eingebucht','werkstatt')),
            location TEXT NOT NULL DEFAULT '',note TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL)""")
        mcols={r[1] for r in c.execute("PRAGMA table_info(movements)")}
        if "location" not in mcols:
            c.execute("ALTER TABLE movements ADD COLUMN location TEXT NOT NULL DEFAULT ''")
        movement_sql=c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='movements'").fetchone()[0] or ""
        if "'verfuegbar'" not in movement_sql or "'werkstatt'" not in movement_sql:
            c.execute("""CREATE TABLE movements_new(
                id INTEGER PRIMARY KEY AUTOINCREMENT,item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
                action TEXT NOT NULL CHECK(action IN ('verfuegbar','eingebucht','werkstatt')),
                location TEXT NOT NULL DEFAULT '',note TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL)""")
            c.execute("""INSERT INTO movements_new(id,item_id,action,location,note,created_at)
                SELECT id,item_id,CASE action WHEN 'ausgebucht' THEN 'werkstatt'
                WHEN 'werkstatt' THEN 'werkstatt' WHEN 'verfuegbar' THEN 'verfuegbar' ELSE 'eingebucht' END,
                location,note,created_at FROM movements""")
            c.execute("DROP TABLE movements")
            c.execute("ALTER TABLE movements_new RENAME TO movements")
        c.execute("CREATE INDEX IF NOT EXISTS idx_movements_item ON movements(item_id,created_at DESC)")
        c.execute("""CREATE TABLE IF NOT EXISTS login_attempts(
            scope TEXT NOT NULL, client_ip TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
            window_start INTEGER NOT NULL, PRIMARY KEY(scope,client_ip))""")
        c.commit()
    finally:
        c.close()

def login_required(fn):
    @wraps(fn)
    def wrapped(*a,**kw):
        if APP_PASSWORD and not session.get("authenticated"):
            if request.path.startswith("/api/"): return jsonify(error="Bitte zuerst anmelden."),401
            return redirect(url_for("login"))
        return fn(*a,**kw)
    return wrapped

def geraetewart_required(fn):
    @wraps(fn)
    def wrapped(*a,**kw):
        if not GERAETE_WART_PASSWORD:
            if request.path.startswith("/api/"): return jsonify(error="Gerätewart-Passwort ist noch nicht konfiguriert."),503
            return render_template("geraetewart_login.html",configured=False)
        if not session.get("geraetewart"):
            if request.path.startswith("/api/"): return jsonify(error="Nur Gerätewarte dürfen diese Aktion ausführen."),403
            return redirect(url_for("geraetewart_login"))
        return fn(*a,**kw)
    return wrapped

def login_limited(scope):
    row=db().execute("SELECT attempts,window_start FROM login_attempts WHERE scope=? AND client_ip=?",(scope,request.remote_addr or "unknown")).fetchone()
    if not row: return False
    return row["attempts"]>=5 and int(datetime.now(timezone.utc).timestamp())-row["window_start"]<900

def record_login_failure(scope):
    ip=request.remote_addr or "unknown"
    stamp=int(datetime.now(timezone.utc).timestamp())
    row=db().execute("SELECT attempts,window_start FROM login_attempts WHERE scope=? AND client_ip=?",(scope,ip)).fetchone()
    if not row or stamp-row["window_start"]>=900:
        db().execute("INSERT OR REPLACE INTO login_attempts(scope,client_ip,attempts,window_start) VALUES(?,?,1,?)",(scope,ip,stamp))
    else:
        db().execute("UPDATE login_attempts SET attempts=attempts+1 WHERE scope=? AND client_ip=?",(scope,ip))
    db().commit()

def clear_login_failures(scope):
    db().execute("DELETE FROM login_attempts WHERE scope=? AND client_ip=?",(scope,request.remote_addr or "unknown"))
    db().commit()

@app.get("/login")
def login():
    if not APP_PASSWORD: return redirect(url_for("index"))
    return render_template("login.html")

@app.post("/login")
def do_login():
    if login_limited("app"):
        return "Zu viele fehlgeschlagene Anmeldeversuche. Bitte 15 Minuten warten.",429
    if APP_PASSWORD and hmac.compare_digest(request.form.get("password",""),APP_PASSWORD):
        clear_login_failures("app")
        session.clear()
        session.permanent=True
        session["authenticated"]=True
        return redirect(url_for("index"))
    record_login_failure("app")
    flash("Passwort ist nicht korrekt.")
    return redirect(url_for("login"))

@app.get("/geraetewart/login")
def geraetewart_login():
    if session.get("geraetewart"): return redirect(url_for("geraetewart"))
    return render_template("geraetewart_login.html",configured=bool(GERAETE_WART_PASSWORD))

@app.post("/geraetewart/login")
def do_geraetewart_login():
    if login_limited("geraetewart"):
        return "Zu viele fehlgeschlagene Anmeldeversuche. Bitte 15 Minuten warten.",429
    if GERAETE_WART_PASSWORD and hmac.compare_digest(request.form.get("password",""),GERAETE_WART_PASSWORD):
        clear_login_failures("geraetewart")
        session.clear()
        session.permanent=True
        session["authenticated"]=True
        session["geraetewart"]=True
        return redirect(url_for("geraetewart"))
    record_login_failure("geraetewart")
    flash("Gerätewart-Passwort ist nicht korrekt oder nicht konfiguriert.")
    return redirect(url_for("geraetewart_login"))

@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login") if APP_PASSWORD else url_for("index"))

@app.post("/geraetewart/logout")
def geraetewart_logout():
    session.clear()
    return redirect(url_for("geraetewart_login"))

@app.get("/")
@login_required
def index():
    return render_template("index.html")

@app.get("/geraetewart")
@geraetewart_required
def geraetewart():
    return render_template("geraetewart.html")

@app.get("/sw.js")
def service_worker():
    response=app.send_static_file("sw.js")
    response.headers["Cache-Control"]="no-cache"
    response.headers["Service-Worker-Allowed"]="/"
    return response

@app.get("/api/items")
@geraetewart_required
def list_items():
    q=request.args.get("q","").strip()
    status=request.args.get("status","").strip()
    sql="SELECT i.* FROM items i WHERE 1=1"
    p=[]
    if q:
        sql+=" AND (i.barcode LIKE ? OR i.name LIKE ?)"
        p.extend([f"%{q}%"]*2)
    if status in ("verfuegbar","eingebucht","werkstatt"):
        sql+=" AND i.status=?"
        p.append(status)
    sql+=" ORDER BY i.id ASC"
    return jsonify([dict(x) for x in db().execute(sql,p).fetchall()])

@app.get("/api/items/<int:item_id>")
@login_required
def get_item(item_id):
    x=db().execute("SELECT * FROM items WHERE id=?",(item_id,)).fetchone()
    if not x: return jsonify(error="Gerät nicht gefunden."),404
    return jsonify(dict(x))

@app.get("/api/items/<int:item_id>/history")
@geraetewart_required
def item_history(item_id):
    item=db().execute("SELECT id FROM items WHERE id=?",(item_id,)).fetchone()
    if not item: return jsonify(error="Gerät nicht gefunden."),404
    rows=db().execute("SELECT action,location,note,created_at FROM movements WHERE item_id=? ORDER BY id DESC LIMIT 50",(item_id,)).fetchall()
    return jsonify([dict(m) for m in rows])

@app.get("/api/barcode/<path:barcode>")
@login_required
def find_barcode(barcode):
    x=db().execute("SELECT * FROM items WHERE barcode=?",(normalize_barcode(barcode),)).fetchone()
    return (jsonify(dict(x)),200) if x else (jsonify(found=False,barcode=barcode.strip(),error="Barcode ist noch nicht im Inventar erfasst."),404)

@app.post("/api/items")
@geraetewart_required
def create_item():
    d=request.get_json(silent=True)
    if not isinstance(d,dict): return jsonify(error="Ungültige JSON-Daten."),400
    barcode=normalize_barcode(d.get("barcode",""))
    if not barcode: return jsonify(error="Barcode ist erforderlich."),400
    stamp=now()
    try:
        cur=db().execute("INSERT INTO items(barcode,name,description,status,location,updated_at) VALUES(?,?,?,'verfuegbar','',?)",(barcode,barcode,"",stamp))
        db().execute("INSERT INTO movements(item_id,action,location,note,created_at) VALUES(?,'verfuegbar','',?,?)",(cur.lastrowid,"Vom Gerätewart angelegt",stamp))
        db().commit()
        return jsonify(id=cur.lastrowid),201
    except sqlite3.IntegrityError:
        db().rollback()
        return jsonify(error="Diese Kennung ist bereits vorhanden."),409

@app.post("/api/items/<int:item_id>/movement")
@login_required
def movement(item_id):
    db().execute("BEGIN IMMEDIATE")
    d=request.get_json(silent=True)
    if not isinstance(d,dict): return jsonify(error="Ungültige JSON-Daten."),400
    action=d.get("action")
    note=str(d.get("note","")).strip()
    location=str(d.get("location","")).strip()
    item=db().execute("SELECT * FROM items WHERE id=?",(item_id,)).fetchone()
    if not item: return jsonify(error="Gerät nicht gefunden."),404
    stamp=now()
    if action=="eingebucht":
        if item["status"]!="verfuegbar":
            return jsonify(error="Dieses Gerät ist nicht verfügbar. Geräte im Werkstattstatus müssen zuerst vom Gerätewart freigegeben werden."),409
        if location not in LOCATIONS: return jsonify(error="Bitte einen gültigen Standort auswählen."),400
        changed=db().execute("UPDATE items SET status='eingebucht',location=?,updated_at=? WHERE id=? AND status='verfuegbar'",(location,stamp,item_id))
        if changed.rowcount!=1:
            db().rollback()
            return jsonify(error="Der Gerätestatus wurde zwischenzeitlich geändert. Bitte neu laden."),409
    elif action=="werkstatt":
        if item["status"]!="eingebucht":
            return jsonify(error="Nur eingebuchte Geräte können in den Werkstattstatus wechseln."),409
        location=item["location"] or ""
        changed=db().execute("UPDATE items SET status='werkstatt',updated_at=? WHERE id=? AND status='eingebucht'",(stamp,item_id))
        if changed.rowcount!=1:
            db().rollback()
            return jsonify(error="Der Gerätestatus wurde zwischenzeitlich geändert. Bitte neu laden."),409
    else:
        return jsonify(error="Ungültiger Statuswechsel."),400
    db().execute("INSERT INTO movements(item_id,action,location,note,created_at) VALUES(?,?,?,?,?)",(item_id,action,location,note,stamp))
    db().commit()
    return jsonify(success=True)

@app.post("/api/items/<int:item_id>/release")
@geraetewart_required
def release_item(item_id):
    db().execute("BEGIN IMMEDIATE")
    item=db().execute("SELECT * FROM items WHERE id=?",(item_id,)).fetchone()
    if not item: return jsonify(error="Gerät nicht gefunden."),404
    if item["status"]!="werkstatt": return jsonify(error="Nur Geräte im Werkstattstatus können freigegeben werden."),409
    stamp=now()
    changed=db().execute("UPDATE items SET status='verfuegbar',location='',updated_at=? WHERE id=? AND status='werkstatt'",(stamp,item_id))
    if changed.rowcount!=1:
        db().rollback()
        return jsonify(error="Der Gerätestatus wurde zwischenzeitlich geändert. Bitte neu laden."),409
    db().execute("INSERT INTO movements(item_id,action,location,note,created_at) VALUES(?,'verfuegbar','',?,?)",(item_id,"Vom Gerätewart freigegeben",stamp))
    db().commit()
    return jsonify(success=True)

@app.get("/api/manager-stats")
@geraetewart_required
def manager_stats():
    counts={"verfuegbar":0,"eingebucht":0,"werkstatt":0}
    for r in db().execute("SELECT status,COUNT(*) n FROM items GROUP BY status"):
        counts[r["status"]]=r["n"]
    counts["gesamt"]=sum(counts.values())
    return jsonify(counts)

@app.get("/api/stats")
@login_required
def stats():
    counts={"verfuegbar":0,"eingebucht":0,"werkstatt":0}
    for r in db().execute("SELECT status,COUNT(*) n FROM items GROUP BY status"):
        counts[r["status"]]=r["n"]
    counts["gesamt"]=sum(counts.values())
    return jsonify(counts)

@app.get("/health")
def health():
    return jsonify(status="ok")

init_db()
if __name__=="__main__":
    app.run(host="0.0.0.0",port=8080)
