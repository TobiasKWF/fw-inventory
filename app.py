import os, sqlite3
from datetime import datetime, timezone
from functools import wraps
from flask import Flask, g, jsonify, render_template, request, session, redirect, url_for, flash
APP_DIR=os.path.dirname(os.path.abspath(__file__))
DB_PATH=os.environ.get("DATABASE_PATH",os.path.join(APP_DIR,"data","inventory.db"))
APP_PASSWORD=os.environ.get("APP_PASSWORD","")
app=Flask(__name__); app.secret_key=os.environ.get("SECRET_KEY","change-this-secret-key")
app.config.update(SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE="Lax",SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE","0")=="1")
os.makedirs(os.path.dirname(DB_PATH),exist_ok=True)
def db():
    if "db" not in g:
        g.db=sqlite3.connect(DB_PATH); g.db.row_factory=sqlite3.Row; g.db.execute("PRAGMA foreign_keys=ON")
    return g.db
@app.teardown_appcontext
def close_db(_error=None):
    conn=g.pop("db",None)
    if conn is not None: conn.close()
def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds")
def init_db():
    with sqlite3.connect(DB_PATH) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY AUTOINCREMENT,barcode TEXT NOT NULL UNIQUE,name TEXT NOT NULL,description TEXT NOT NULL DEFAULT '',status TEXT NOT NULL DEFAULT 'eingebucht' CHECK(status IN ('eingebucht','ausgebucht')),location TEXT NOT NULL DEFAULT '',updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS movements(id INTEGER PRIMARY KEY AUTOINCREMENT,item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,action TEXT NOT NULL CHECK(action IN ('eingebucht','ausgebucht')),location TEXT NOT NULL DEFAULT '',note TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_movements_item ON movements(item_id,created_at DESC);
        """)
        item_cols={r[1] for r in c.execute("PRAGMA table_info(items)")}
        if "location" not in item_cols: c.execute("ALTER TABLE items ADD COLUMN location TEXT NOT NULL DEFAULT ''")
        movement_cols={r[1] for r in c.execute("PRAGMA table_info(movements)")}
        if "location" not in movement_cols: c.execute("ALTER TABLE movements ADD COLUMN location TEXT NOT NULL DEFAULT ''")
def login_required(fn):
    @wraps(fn)
    def wrapped(*a,**kw):
        if APP_PASSWORD and not session.get("authenticated"):
            if request.path.startswith("/api/"): return jsonify(error="Bitte zuerst anmelden."),401
            return redirect(url_for("login"))
        return fn(*a,**kw)
    return wrapped
@app.get("/login")
def login():
    if not APP_PASSWORD: return redirect(url_for("index"))
    return render_template("login.html")
@app.post("/login")
def do_login():
    if request.form.get("password","")==APP_PASSWORD:
        session["authenticated"]=True; return redirect(url_for("index"))
    flash("Passwort ist nicht korrekt."); return redirect(url_for("login"))
@app.post("/logout")
def logout():
    session.clear(); return redirect(url_for("login") if APP_PASSWORD else url_for("index"))
@app.get("/")
@login_required
def index(): return render_template("index.html")
@app.get("/api/items")
@login_required
def list_items():
    q=request.args.get("q","").strip(); status=request.args.get("status","").strip()
    sql="SELECT i.*,(SELECT COUNT(*) FROM movements m WHERE m.item_id=i.id) movement_count FROM items i WHERE 1=1"; p=[]
    if q: sql+=" AND (i.name LIKE ? OR i.barcode LIKE ? OR i.description LIKE ?)"; p.extend([f"%{q}%"]*3)
    if status in ("eingebucht","ausgebucht"): sql+=" AND i.status=?"; p.append(status)
    sql+=" ORDER BY i.name COLLATE NOCASE"
    return jsonify([dict(x) for x in db().execute(sql,p).fetchall()])
@app.get("/api/items/<int:item_id>")
@login_required
def get_item(item_id):
    x=db().execute("SELECT * FROM items WHERE id=?",(item_id,)).fetchone()
    if not x: return jsonify(error="Artikel nicht gefunden."),404
    out=dict(x); out["movements"]=[dict(m) for m in db().execute("SELECT action,location,note,created_at FROM movements WHERE item_id=? ORDER BY id DESC LIMIT 30",(item_id,)).fetchall()]
    return jsonify(out)
@app.get("/api/barcode/<path:barcode>")
@login_required
def find_barcode(barcode):
    x=db().execute("SELECT * FROM items WHERE barcode=?",(barcode.strip(),)).fetchone()
    return (jsonify(dict(x)),200) if x else (jsonify(found=False,barcode=barcode.strip()),404)
LOCATIONS=("HLF-T","HLF-B","TLF16/25","DLK","GWA","Lager")
@app.post("/api/items")
@login_required
def create_item():
    d=request.get_json(silent=True) or {}; barcode=str(d.get("barcode","")).strip(); name=str(d.get("name","")).strip(); desc=str(d.get("description","")).strip(); location=str(d.get("location","")).strip()
    if not barcode or not name: return jsonify(error="Barcode und Artikelname sind erforderlich."),400
    if location not in LOCATIONS: return jsonify(error="Bitte einen gültigen Standort auswählen."),400
    try:
        stamp=now()
        cur=db().execute("INSERT INTO items(barcode,name,description,status,location,updated_at) VALUES(?,?,?,'eingebucht',?,?)",(barcode,name,desc,location,stamp))
        db().execute("INSERT INTO movements(item_id,action,location,note,created_at) VALUES(?,'eingebucht',?,'Artikel angelegt',?)",(cur.lastrowid,location,stamp)); db().commit()
        return jsonify(id=cur.lastrowid),201
    except sqlite3.IntegrityError:
        db().rollback(); return jsonify(error="Dieser Barcode ist bereits vorhanden."),409
@app.post("/api/items/<int:item_id>/movement")
@login_required
def movement(item_id):
    d=request.get_json(silent=True) or {}; action=d.get("action"); note=str(d.get("note","")).strip(); location=str(d.get("location","")).strip()
    if action not in ("eingebucht","ausgebucht"): return jsonify(error="Ungültiger Buchungsstatus."),400
    if action=="eingebucht" and location not in LOCATIONS: return jsonify(error="Bitte einen gültigen Standort auswählen."),400
    if not db().execute("SELECT id FROM items WHERE id=?",(item_id,)).fetchone(): return jsonify(error="Artikel nicht gefunden."),404
    stamp=now()
    if action=="eingebucht": db().execute("UPDATE items SET status=?,location=?,updated_at=? WHERE id=?",(action,location,stamp,item_id))
    else:
        current=db().execute("SELECT location FROM items WHERE id=?",(item_id,)).fetchone()["location"]
        location=current or ""
        db().execute("UPDATE items SET status=?,updated_at=? WHERE id=?",(action,stamp,item_id))
    db().execute("INSERT INTO movements(item_id,action,location,note,created_at) VALUES(?,?,?,?,?)",(item_id,action,location,note,stamp)); db().commit()
    return jsonify(success=True)
@app.get("/api/stats")
@login_required
def stats():
    counts={"eingebucht":0,"ausgebucht":0}
    for r in db().execute("SELECT status,COUNT(*) n FROM items GROUP BY status"): counts[r["status"]]=r["n"]
    counts["gesamt"]=counts["eingebucht"]+counts["ausgebucht"]; return jsonify(counts)
@app.get("/health")
def health(): return jsonify(status="ok")
init_db()
if __name__=="__main__": app.run(host="0.0.0.0",port=8080)
