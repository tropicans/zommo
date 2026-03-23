import csv
import json
import os
import tempfile
from datetime import datetime, timedelta


BASE_PATH = os.getenv("HOME") or os.getcwd()
CSV_PATH = os.path.join(BASE_PATH, "meetings.csv")
REC_PATH = os.path.join(BASE_PATH, "recordings")
AUDIO_PATH = os.path.join(BASE_PATH, "audio")
LOG_DIR = os.path.join(BASE_PATH, "logs")
LOG_PATH = os.path.join(LOG_DIR, "zoomrec.log")
STATE_PATH = os.path.join(BASE_PATH, "runtime_state.json")
MANUAL_RUN_PATH = os.path.join(BASE_PATH, "manual_run.json")
CSV_DELIMITER = ";"
MEETING_FIELDS = [
    "weekday",
    "time",
    "duration",
    "id",
    "password",
    "description",
    "record",
]
WEEKDAYS = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]
STATUS_LABELS = {
    "idle": "Idle",
    "joining": "Joining",
    "waiting_for_host": "Waiting for host",
    "waiting_room": "Waiting room",
    "joining_audio": "Joining audio",
    "recording": "Recording",
    "failed": "Failed",
    "ended": "Ended",
}


def ensure_parent_dir(file_path):
    parent = os.path.dirname(file_path)
    if parent:
        os.makedirs(parent, exist_ok=True)


def write_json_atomic(file_path, payload):
    ensure_parent_dir(file_path)
    fd, temp_path = tempfile.mkstemp(
        prefix="zoomrec-", suffix=".tmp", dir=os.path.dirname(file_path) or None
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
        os.replace(temp_path, file_path)
    except Exception:
        if os.path.exists(temp_path):
            os.unlink(temp_path)
        raise


def read_json_file(file_path, default_value):
    if not os.path.exists(file_path):
        return default_value
    try:
        with open(file_path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError, json.JSONDecodeError):
        return default_value


def default_runtime_state():
    return {
        "status": "idle",
        "active_meeting": "",
        "last_error": "",
        "last_event": "",
        "updated_at": "",
        "started_at": "",
        "recording_file": "",
        "scheduler_loaded": False,
        "meeting_count": 0,
    }


def read_runtime_state():
    state = default_runtime_state()
    state.update(read_json_file(STATE_PATH, {}))
    return state


def update_runtime_state(**changes):
    state = read_runtime_state()
    state.update(changes)
    state["updated_at"] = datetime.now().isoformat(timespec="seconds")
    write_json_atomic(STATE_PATH, state)


def normalize_meeting(row):
    meeting = {field: str(row.get(field, "")).strip() for field in MEETING_FIELDS}
    meeting["weekday"] = meeting["weekday"].lower()
    meeting["record"] = "true" if meeting["record"].lower() == "true" else "false"
    meeting["enabled"] = meeting["record"] == "true"
    meeting["join_type"] = (
        "url" if meeting["id"].startswith(("https://", "http://")) else "id"
    )
    return meeting


def load_meetings():
    if not os.path.exists(CSV_PATH):
        return []
    meetings = []
    with open(CSV_PATH, mode="r", encoding="utf-8", newline="") as csv_file:
        reader = csv.DictReader(csv_file, delimiter=CSV_DELIMITER)
        for index, row in enumerate(reader):
            meeting = normalize_meeting(row)
            meeting["index"] = index
            meetings.append(meeting)
    return meetings


def save_meetings(meetings):
    ensure_parent_dir(CSV_PATH)
    fd, temp_path = tempfile.mkstemp(
        prefix="meetings-", suffix=".csv", dir=os.path.dirname(CSV_PATH) or None
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle, fieldnames=MEETING_FIELDS, delimiter=CSV_DELIMITER
            )
            writer.writeheader()
            for meeting in meetings:
                normalized = normalize_meeting(meeting)
                writer.writerow({field: normalized[field] for field in MEETING_FIELDS})
        os.replace(temp_path, CSV_PATH)
    except Exception:
        if os.path.exists(temp_path):
            os.unlink(temp_path)
        raise


def meetings_file_status():
    file_exists = os.path.exists(CSV_PATH)
    parent_dir = os.path.dirname(CSV_PATH) or "."
    writable = (
        os.access(CSV_PATH, os.W_OK) if file_exists else os.access(parent_dir, os.W_OK)
    )
    return {
        "path": CSV_PATH,
        "exists": file_exists,
        "writable": writable,
        "read_only": not writable,
    }


def validate_meeting(form_data):
    meeting = normalize_meeting(form_data)
    errors = {}

    if meeting["weekday"] not in WEEKDAYS:
        errors["weekday"] = "Choose a valid weekday."

    try:
        datetime.strptime(meeting["time"], "%H:%M")
    except ValueError:
        errors["time"] = "Use 24-hour time in HH:MM format."

    try:
        duration = int(meeting["duration"])
        if duration <= 0:
            raise ValueError
    except ValueError:
        errors["duration"] = "Duration must be a positive number of minutes."

    if not meeting["id"]:
        errors["id"] = "Meeting ID or Zoom URL is required."

    if not meeting["description"]:
        errors["description"] = "Description is used for recording names."

    return meeting, errors


def next_meeting_from(meetings, now=None):
    if now is None:
        now = datetime.now()

    candidates = []
    weekday_index = {name: index for index, name in enumerate(WEEKDAYS)}
    for meeting in meetings:
        if meeting.get("record") != "true":
            continue
        try:
            time_value = datetime.strptime(meeting["time"], "%H:%M")
        except ValueError:
            continue
        target_day = weekday_index.get(meeting["weekday"])
        if target_day is None:
            continue
        days_ahead = (target_day - now.weekday()) % 7
        candidate = now.replace(
            hour=time_value.hour, minute=time_value.minute, second=0, microsecond=0
        ) + timedelta(days=days_ahead)
        if candidate < now:
            candidate += timedelta(days=7)
        enriched = dict(meeting)
        enriched["next_run_at"] = candidate
        candidates.append(enriched)

    if not candidates:
        return None
    return min(candidates, key=lambda item: item["next_run_at"])


def list_recordings():
    if not os.path.isdir(REC_PATH):
        return []
    recordings = []
    for name in os.listdir(REC_PATH):
        file_path = os.path.join(REC_PATH, name)
        if not os.path.isfile(file_path):
            continue
        if not name.lower().endswith((".mkv", ".mp4")):
            continue
        stat = os.stat(file_path)
        recordings.append(
            {
                "name": name,
                "path": file_path,
                "size_bytes": stat.st_size,
                "modified_at": datetime.fromtimestamp(stat.st_mtime),
            }
        )
    recordings.sort(key=lambda item: item["modified_at"], reverse=True)
    return recordings


def list_log_lines(limit=200):
    if not os.path.exists(LOG_PATH):
        return []

    # Read only the tail of the file to avoid loading entire log into memory
    lines = []
    try:
        with open(LOG_PATH, "rb") as handle:
            handle.seek(0, 2)  # Seek to end
            file_size = handle.tell()
            if file_size == 0:
                return []
            # Start with a reasonable chunk size, grow if needed
            chunk_size = min(file_size, limit * 512)
            while len(lines) < limit + 1 and chunk_size <= file_size:
                handle.seek(max(file_size - chunk_size, 0))
                data = handle.read().decode("utf-8", errors="replace")
                lines = data.splitlines()
                if chunk_size >= file_size:
                    break
                chunk_size = min(chunk_size * 2, file_size)
            lines = lines[-limit:]
    except OSError:
        return []

    parsed = []
    for line in lines:
        raw_line = line.rstrip()
        level = "INFO"
        message = raw_line
        timestamp = ""
        parts = raw_line.split(" ", 3)
        if len(parts) >= 4:
            timestamp = parts[0] + " " + parts[1]
            level = parts[2]
            message = parts[3]
        parsed.append(
            {
                "timestamp": timestamp,
                "level": level,
                "message": message,
                "raw": raw_line,
            }
        )
    return parsed


def queue_manual_run(meeting):
    payload = {
        "meet_id": meeting["id"],
        "meet_pw": meeting["password"],
        "duration": int(meeting["duration"]) * 60,
        "description": meeting["description"],
        "queued_at": datetime.now().isoformat(timespec="seconds"),
    }
    write_json_atomic(MANUAL_RUN_PATH, payload)


def pop_manual_run():
    payload = read_json_file(MANUAL_RUN_PATH, None)
    if payload is not None and os.path.exists(MANUAL_RUN_PATH):
        os.unlink(MANUAL_RUN_PATH)
    return payload


def format_bytes(size_bytes):
    value = float(size_bytes)
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if value < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{size_bytes} B"


def storage_summary():
    recordings = list_recordings()
    total_bytes = sum(r["size_bytes"] for r in recordings)
    return {
        "path": REC_PATH,
        "count": len(recordings),
        "total_bytes": total_bytes,
        "total_label": format_bytes(total_bytes),
    }


def settings_snapshot():
    meetings_status = meetings_file_status()
    return {
        "display_name": os.getenv("DISPLAY_NAME") or "",
        "time_zone": os.getenv("TZ") or "",
        "telegram_bot_token": os.getenv("TELEGRAM_BOT_TOKEN") or "",
        "telegram_chat_id": os.getenv("TELEGRAM_CHAT_ID") or "",
        "debug": os.getenv("DEBUG") or "False",
        "vnc_port": os.getenv("VNC_PORT") or "5901",
        "display": os.getenv("DISPLAY") or ":1",
        "meetings_path": CSV_PATH,
        "meetings_writable": meetings_status["writable"],
        "recordings_path": REC_PATH,
        "audio_path": AUDIO_PATH,
        "log_path": LOG_PATH,
    }
