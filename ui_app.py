import os
from base64 import b64decode
from datetime import datetime

from flask import (
    Flask,
    flash,
    Response,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)

from ui_backend import CSV_PATH
from ui_backend import LOG_PATH
from ui_backend import REC_PATH
from ui_backend import STATUS_LABELS
from ui_backend import WEEKDAYS
from ui_backend import format_bytes
from ui_backend import list_log_lines
from ui_backend import list_recordings
from ui_backend import load_meetings
from ui_backend import meetings_file_status
from ui_backend import next_meeting_from
from ui_backend import normalize_meeting
from ui_backend import queue_manual_run
from ui_backend import read_runtime_state
from ui_backend import save_meetings
from ui_backend import settings_snapshot
from ui_backend import storage_summary
from ui_backend import validate_meeting


app = Flask(__name__)
app.secret_key = os.getenv("ZOOMREC_UI_SECRET", "zoomrec-ui-secret")
UI_USERNAME = os.getenv("ZOOMREC_UI_USERNAME", "")
UI_PASSWORD = os.getenv("ZOOMREC_UI_PASSWORD", "")


@app.template_filter("datetime_label")
def datetime_label(value):
    if not value:
        return "-"
    if isinstance(value, datetime):
        return value.strftime("%a %H:%M")
    try:
        parsed = datetime.fromisoformat(str(value))
        return parsed.strftime("%b %d, %H:%M:%S")
    except ValueError:
        return value


@app.template_filter("bytes_label")
def bytes_label(value):
    return format_bytes(value)


def layout_context(page_name):
    meetings = load_meetings()
    state = read_runtime_state()
    next_meeting = next_meeting_from(meetings)
    meetings_status = meetings_file_status()
    return {
        "page_name": page_name,
        "state": state,
        "state_label": STATUS_LABELS.get(state.get("status"), "Idle"),
        "meetings_count": len(meetings),
        "recorded_count": len(list_recordings()),
        "next_meeting": next_meeting,
        "meetings_status": meetings_status,
    }


def auth_enabled():
    return bool(UI_USERNAME and UI_PASSWORD)


def unauthorized_response():
    return Response(
        "Authentication required",
        401,
        {"WWW-Authenticate": 'Basic realm="ZoomRec UI"'},
    )


@app.before_request
def require_basic_auth():
    if not auth_enabled():
        return None

    authorization = request.headers.get("Authorization", "")
    if not authorization.startswith("Basic "):
        return unauthorized_response()

    try:
        decoded = b64decode(authorization.split(" ", 1)[1]).decode("utf-8")
        username, password = decoded.split(":", 1)
    except (ValueError, UnicodeDecodeError):
        return unauthorized_response()

    if username != UI_USERNAME or password != UI_PASSWORD:
        return unauthorized_response()

    return None


@app.get("/")
def dashboard():
    meetings = load_meetings()
    logs = list_log_lines(limit=8)
    storage = storage_summary()
    context = layout_context("dashboard")
    context.update(
        {
            "meetings": meetings,
            "storage": storage,
            "logs": logs,
        }
    )
    return render_template("dashboard.html", **context)


@app.get("/meetings")
def meetings():
    all_meetings = load_meetings()
    weekday = request.args.get("weekday", "all").lower()
    enabled = request.args.get("enabled", "all").lower()
    search = request.args.get("q", "").strip().lower()

    filtered = []
    for meeting in all_meetings:
        if weekday != "all" and meeting["weekday"] != weekday:
            continue
        if enabled == "enabled" and meeting["record"] != "true":
            continue
        if enabled == "disabled" and meeting["record"] != "false":
            continue
        if (
            search
            and search not in meeting["description"].lower()
            and search not in meeting["id"].lower()
        ):
            continue
        filtered.append(meeting)

    context = layout_context("meetings")
    context.update(
        {
            "meetings": filtered,
            "filters": {
                "weekday": weekday,
                "enabled": enabled,
                "q": request.args.get("q", ""),
            },
            "weekdays": WEEKDAYS,
        }
    )
    return render_template("meetings.html", **context)


@app.route("/meetings/new", methods=["GET", "POST"])
def meetings_new():
    if request.method == "POST":
        meeting, errors = validate_meeting(request.form)
        if not errors:
            try:
                meetings_list = load_meetings()
                meetings_list.append(meeting)
                save_meetings(meetings_list)
                flash(
                    "Meeting added. The recorder will reload the schedule automatically.",
                    "success",
                )
                return redirect(url_for("meetings"))
            except OSError as exc:
                flash(f"Could not save meetings.csv: {exc}", "error")
        context = layout_context("meetings")
        context.update(
            {
                "form_mode": "new",
                "meeting": meeting,
                "errors": errors,
                "weekdays": WEEKDAYS,
            }
        )
        return render_template("meeting_form.html", **context)

    empty = normalize_meeting(
        {
            "weekday": "monday",
            "time": "",
            "duration": "60",
            "id": "",
            "password": "",
            "description": "",
            "record": "true",
        }
    )
    context = layout_context("meetings")
    context.update(
        {"form_mode": "new", "meeting": empty, "errors": {}, "weekdays": WEEKDAYS}
    )
    return render_template("meeting_form.html", **context)


@app.route("/meetings/<int:index>/edit", methods=["GET", "POST"])
def meetings_edit(index):
    meetings_list = load_meetings()
    if index < 0 or index >= len(meetings_list):
        flash("Meeting not found.", "error")
        return redirect(url_for("meetings"))

    if request.method == "POST":
        meeting, errors = validate_meeting(request.form)
        if not errors:
            try:
                meetings_list[index] = meeting
                save_meetings(meetings_list)
                flash("Meeting updated.", "success")
                return redirect(url_for("meetings"))
            except OSError as exc:
                flash(f"Could not save meetings.csv: {exc}", "error")
        context = layout_context("meetings")
        context.update(
            {
                "form_mode": "edit",
                "meeting": meeting,
                "errors": errors,
                "meeting_index": index,
                "weekdays": WEEKDAYS,
            }
        )
        return render_template("meeting_form.html", **context)

    context = layout_context("meetings")
    context.update(
        {
            "form_mode": "edit",
            "meeting": meetings_list[index],
            "errors": {},
            "meeting_index": index,
            "weekdays": WEEKDAYS,
        }
    )
    return render_template("meeting_form.html", **context)


@app.post("/meetings/<int:index>/delete")
def meetings_delete(index):
    meetings_list = load_meetings()
    if 0 <= index < len(meetings_list):
        try:
            removed = meetings_list.pop(index)
            save_meetings(meetings_list)
            flash(f"Deleted meeting '{removed['description']}'.", "success")
        except OSError as exc:
            flash(f"Could not update meetings.csv: {exc}", "error")
    else:
        flash("Meeting not found.", "error")
    return redirect(url_for("meetings"))


@app.post("/meetings/<int:index>/toggle")
def meetings_toggle(index):
    meetings_list = load_meetings()
    if 0 <= index < len(meetings_list):
        try:
            meeting = meetings_list[index]
            meeting["record"] = "false" if meeting["record"] == "true" else "true"
            save_meetings(meetings_list)
            flash(
                f"{'Enabled' if meeting['record'] == 'true' else 'Disabled'} automatic recording for '{meeting['description']}'.",
                "success",
            )
        except OSError as exc:
            flash(f"Could not update meetings.csv: {exc}", "error")
    else:
        flash("Meeting not found.", "error")
    return redirect(url_for("meetings"))


@app.post("/meetings/<int:index>/run")
def meetings_run(index):
    meetings_list = load_meetings()
    if 0 <= index < len(meetings_list):
        queue_manual_run(meetings_list[index])
        flash(
            f"Queued '{meetings_list[index]['description']}' for an immediate run.",
            "success",
        )
    else:
        flash("Meeting not found.", "error")
    return redirect(url_for("meetings"))


@app.get("/recordings")
def recordings():
    context = layout_context("recordings")
    context.update(
        {
            "recordings": list_recordings(),
            "storage": storage_summary(),
            "recordings_path": REC_PATH,
        }
    )
    return render_template("recordings.html", **context)


@app.get("/recordings/download/<path:name>")
def recordings_download(name):
    return send_from_directory(REC_PATH, name, as_attachment=True)


@app.post("/recordings/delete/<path:name>")
def recordings_delete(name):
    file_path = os.path.join(REC_PATH, name)
    if os.path.isfile(file_path):
        os.unlink(file_path)
        flash(f"Deleted recording '{name}'.", "success")
    else:
        flash("Recording not found.", "error")
    return redirect(url_for("recordings"))


@app.get("/logs")
def logs():
    level = request.args.get("level", "all").upper()
    query = request.args.get("q", "").strip().lower()
    entries = []
    for entry in list_log_lines(limit=200):
        if level != "ALL" and entry["level"].upper() != level:
            continue
        if query and query not in entry["raw"].lower():
            continue
        entries.append(entry)
    context = layout_context("logs")
    context.update(
        {
            "entries": entries,
            "selected_level": level,
            "query": request.args.get("q", ""),
            "log_path": LOG_PATH,
        }
    )
    return render_template("logs.html", **context)


@app.get("/settings")
def settings():
    context = layout_context("settings")
    context.update(
        {"settings": settings_snapshot(), "csv_exists": os.path.exists(CSV_PATH)}
    )
    return render_template("settings.html", **context)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("ZOOMREC_UI_PORT", "8080")), debug=False)
