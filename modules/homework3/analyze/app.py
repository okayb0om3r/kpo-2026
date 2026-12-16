import os

from flask import Flask, jsonify, request

from analyze.heuristic import check_artifact
from common.db import database, timestamp
from common.http import ApiError, call, configure_errors


app = Flask(__name__)
configure_errors(app)
store_url = os.environ.get("STORE_URL", "http://localhost:8001")

with database("analyze") as db:
    db.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            submission_id TEXT PRIMARY KEY,
            assignment_id TEXT NOT NULL,
            status TEXT NOT NULL,
            details TEXT NOT NULL,
            analyzed_at TEXT NOT NULL
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS reports_by_assignment ON reports (assignment_id)")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/reports/<uuid:submission_id>")
def analyze_submission(submission_id):
    existing = report_for(submission_id)
    if existing is not None:
        return report_json(existing)

    path = f"/submissions/{submission_id}"
    submission = call("store", store_url, path)
    artifact = call("store", store_url, path + "/artifact", raw=True)
    if len(artifact) != submission["size_bytes"]:
        raise ApiError(502, "artifact_size_mismatch", "Размер полученного артефакта изменился.")
    success, details = check_artifact(submission["filename"], artifact)

    with database("analyze") as db:
        db.execute("""
            INSERT INTO reports (submission_id, assignment_id, status, details, analyzed_at)
            VALUES (?, ?, ?, ?, ?) ON CONFLICT(submission_id) DO NOTHING
        """, (str(submission_id), submission["assignment_id"],
              "PASSED" if success else "FAILED", details, timestamp()))
    return report_json(report_for(submission_id))


@app.get("/reports/<uuid:submission_id>")
def get_report(submission_id):
    report = report_for(submission_id)
    if report is None:
        raise ApiError(404, "report_not_found", "Отчёт ещё не сформирован или сдача не найдена.")
    return report_json(report)


@app.get("/reports")
def list_reports():
    with database("analyze") as db:
        rows = db.execute("SELECT * FROM reports WHERE assignment_id = ?",
                          (request.args["assignment_id"],)).fetchall()
    return jsonify([report_json(row) for row in rows])


def report_for(submission_id):
    with database("analyze") as db:
        return db.execute("SELECT * FROM reports WHERE submission_id = ?", (str(submission_id),)).fetchone()


def report_json(row):
    return {**dict(row), "success": row["status"] == "PASSED"}
