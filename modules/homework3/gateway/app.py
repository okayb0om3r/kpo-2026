import os
import re
from urllib.parse import urlencode

from flask import Flask, jsonify, request

from common.http import ApiError, MAX_FILE_BYTES, call, configure_errors


app = Flask(__name__, static_url_path="/static")
app.config.update(MAX_CONTENT_LENGTH=MAX_FILE_BYTES + 512 * 1024, MAX_FORM_PARTS=8)
configure_errors(app)
store_url = os.environ.get("STORE_URL", "http://localhost:8001")
analyze_url = os.environ.get("ANALYZE_URL", "http://localhost:8002")


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/submissions")
def create_submission():
    student = request.form.get("student", "").strip()
    if not 1 <= len(student) <= 120 or has_control(student):
        raise ApiError(400, "invalid_student", "Укажите имя студента длиной от 1 до 120 символов.")

    assignment_id = validate_assignment(request.form.get("assignment_id", "").strip())
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        raise ApiError(400, "missing_file", "Приложите файл в поле file.")

    filename = upload.filename.replace("\\", "/").rsplit("/", 1)[-1]
    if not 1 <= len(filename) <= 255 or filename in {".", ".."} or has_control(filename):
        raise ApiError(400, "invalid_filename", "У файла недопустимое имя.")
    content = upload.stream.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise ApiError(413, "file_too_large", "Размер файла превышает 5 МиБ.")

    query = urlencode({"student": student, "assignment_id": assignment_id, "filename": filename})
    submission = call("store", store_url, f"/submissions?{query}", method="POST", body=content,
                      headers={"Content-Type": "application/octet-stream"})
    submission_id = submission["submission_id"]
    try:
        report = run_analysis(submission_id)
    except ApiError as error:
        error.payload["submission_id"] = submission_id
        error.payload["message"] += " Сдача сохранена. Анализ можно повторить по её идентификатору."
        raise
    response = jsonify(submission=submission, report=report)
    response.headers["Location"] = f"/submissions/{submission_id}"
    return response, 201


@app.get("/submissions/<uuid:submission_id>")
def get_submission(submission_id):
    return call("store", store_url, f"/submissions/{submission_id}")


@app.get("/submissions/<uuid:submission_id>/report")
def get_report(submission_id):
    return call("analyze", analyze_url, f"/reports/{submission_id}")


@app.post("/submissions/<uuid:submission_id>/analysis")
def retry_analysis(submission_id):
    return run_analysis(submission_id)


@app.get("/assignments/<assignment_id>/reports")
def assignment_reports(assignment_id):
    assignment_id = validate_assignment(assignment_id)
    query = urlencode({"assignment_id": assignment_id})
    submissions = call("store", store_url, f"/submissions?{query}")
    reports = call("analyze", analyze_url, f"/reports?{query}")
    by_submission = {report["submission_id"]: report for report in reports}

    totals = {"PASSED": 0, "FAILED": 0, "PENDING": 0}
    items = []
    for submission in submissions:
        report = by_submission.get(submission["submission_id"])
        status = report["status"] if report else "PENDING"
        totals[status] += 1
        items.append({"submission": submission, "status": status, "report": report})

    return {"assignment_id": assignment_id, "total": len(items), "counts": totals, "items": items}


def run_analysis(submission_id):
    return call("analyze", analyze_url, f"/reports/{submission_id}", method="POST")


def validate_assignment(assignment_id):
    if not re.fullmatch(r"[\w-]{1,64}", assignment_id):
        raise ApiError(400, "invalid_assignment",
                       "Идентификатор задания должен содержать 1–64 буквы, цифры, дефиса или подчёркивания.")
    return assignment_id


def has_control(value):
    return any(ord(character) < 32 or ord(character) == 127 for character in value)
