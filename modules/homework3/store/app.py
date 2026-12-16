from io import BytesIO
from uuid import uuid4

from flask import Flask, jsonify, request, send_file

from common.db import database, timestamp
from common.http import ApiError, MAX_FILE_BYTES, configure_errors


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_FILE_BYTES
configure_errors(app)
METADATA = "submission_id, student, assignment_id, filename, size_bytes, submitted_at"

with database("store") as db:
    db.execute("""
        CREATE TABLE IF NOT EXISTS submissions (
            submission_id TEXT PRIMARY KEY,
            student TEXT NOT NULL,
            assignment_id TEXT NOT NULL,
            filename TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            submitted_at TEXT NOT NULL,
            artifact BLOB NOT NULL
        )
    """)
    db.execute("""
        CREATE INDEX IF NOT EXISTS submissions_by_assignment
        ON submissions (assignment_id, submitted_at, submission_id)
    """)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/submissions")
def create_submission():
    content = request.get_data()
    fields = request.args
    metadata = {
        "submission_id": str(uuid4()),
        "student": fields["student"],
        "assignment_id": fields["assignment_id"],
        "filename": fields["filename"],
        "size_bytes": len(content),
        "submitted_at": timestamp(),
    }
    with database("store") as db:
        db.execute(f"INSERT INTO submissions ({METADATA}, artifact) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (*metadata.values(), content))
    return metadata, 201


@app.get("/submissions/<uuid:submission_id>")
def get_submission(submission_id):
    return dict(submission_row(METADATA, submission_id))


@app.get("/submissions/<uuid:submission_id>/artifact")
def get_artifact(submission_id):
    row = submission_row("filename, artifact", submission_id)
    return send_file(BytesIO(row["artifact"]), mimetype="application/octet-stream",
                     as_attachment=True, download_name=row["filename"])


@app.get("/submissions")
def list_submissions():
    with database("store") as db:
        rows = db.execute(f"""
            SELECT {METADATA} FROM submissions WHERE assignment_id = ?
            ORDER BY submitted_at DESC, submission_id
        """, (request.args["assignment_id"],)).fetchall()
    return jsonify([dict(row) for row in rows])


def submission_row(columns, submission_id):
    with database("store") as db:
        row = db.execute(f"SELECT {columns} FROM submissions WHERE submission_id = ?",
                         (str(submission_id),)).fetchone()
    if row is None:
        raise ApiError(404, "submission_not_found", "Сдача не найдена.")
    return row
