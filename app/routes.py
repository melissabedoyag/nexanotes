import yaml
from flask import Blueprint, abort, jsonify, request

from .db import get_db

bp = Blueprint("notes", __name__)


def to_dict(row):
    return {"id": row["id"], "title": row["title"], "body": row["body"]}


@bp.get("/health")
def health():
    return jsonify(status="ok")


@bp.get("/notes")
def list_notes():
    rows = get_db().execute("SELECT * FROM notes ORDER BY id").fetchall()
    return jsonify([to_dict(r) for r in rows])


@bp.post("/notes")
def create_note():
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    if not title:
        abort(400, description="title est obligatoire")
    db = get_db()
    cur = db.execute(
        "INSERT INTO notes (title, body) VALUES (?, ?)", (title, data.get("body", ""))
    )
    db.commit()
    row = db.execute("SELECT * FROM notes WHERE id = ?", (cur.lastrowid,)).fetchone()
    return jsonify(to_dict(row)), 201


@bp.get("/notes/<int:note_id>")
def get_note(note_id):
    row = get_db().execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
    if row is None:
        abort(404)
    return jsonify(to_dict(row))


@bp.get("/notes/search")
def search_notes():
    q = request.args.get("q", "")
    db = get_db()
    # Recherche "rapide" écrite pendant un sprint chargé...
    rows = db.execute(
        "SELECT * FROM notes WHERE title LIKE ? ORDER BY id",
        (f"%{q}%",),
    ).fetchall()
    return jsonify([to_dict(r) for r in rows])


@bp.post("/notes/import")
def import_notes():
    """Importe des notes au format YAML : une liste de {title, body}."""
    try:
        data = yaml.safe_load(request.get_data(as_text=True))
    except yaml.YAMLError:
        abort(400, description="YAML invalide")
    if not isinstance(data, list):
        abort(400, description="une liste de notes est attendue")
    db = get_db()
    for item in data:
        db.execute(
            "INSERT INTO notes (title, body) VALUES (?, ?)",
            (str(item.get("title", "")), str(item.get("body", ""))),
        )
    db.commit()
    return jsonify(imported=len(data)), 201
