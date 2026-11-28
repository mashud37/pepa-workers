"""Run child commands as background subprocesses, keep each live log, and pass typed answers in.
The web pages read these records; a chain runs several jobs one after another.
"""
import codecs
import json
import math
import os
import signal
import subprocess
import threading
import time
from datetime import datetime, timedelta

from registry import get_app, get_command
from runner import build_argv, job_environment
from web import paths
from web.settings import SETTINGS

STATUS_LABEL = {
    "running": "Running",
    "ok": "Done",
    "failed": "Failed",
    "cancelled": "Stopped",
    "waiting": "Waiting",
    "skipped": "Skipped",
    "paused": "Paused",
}
# A Library run in one of these states can go on from its first unfinished step.
CONTINUABLE = [
    "failed",
    "cancelled",
    "paused",
]

STOP_WAIT_SECONDS = 5
ESTIMATE_SECONDS = 120
STATUS_SYMBOLS = "✗⚠·▶✓ "
SECONDS_PER_MINUTE = 60
CLOCK_FORMAT = "%H:%M"
DAY_FORMAT = "%d %b, %H:%M"
HISTORY_FOLDER_NAME = "jobs"
HISTORY_SETTING_FILE_NAME = "job-history.json"
# How long finished jobs are kept, in days; 0 keeps them for good.
KEEP_CHOICES = {
    7: "A week",
    30: "30 days",
    90: "90 days",
    365: "A year",
    0: "Forever",
}
KEEP_DAYS = 30
READ_BYTES = 4096
# Asks a child to announce each item it starts and finishes, which the run panel lists.
ITEM_EVENTS = {"PEPA_ITEM_EVENTS": "on"}
ITEM_PREFIX = "pepa-item: "
# What each command's run is called in the run chip and the run window, unless the page that starts it names it.
RUN_LABELS = {
    "pepa-prep extract": "Prepare PDFs",
    "pepa-sum summarize": "Summarise",
    "pepa-sum batches": "Collect summaries from a batch",
    "pepa-read index": "Update search index",
    "pepa-review index": "Update review index",
    "pepa-review biblio": "Look up citations",
    "pepa-review ask": "Ask",
    "pepa-review review": "Ask: notes",
    "pepa-review gaps": "Check a text: literature",
    "pepa-review similar": "Search by document",
    "pepa-review map": "Map",
    "pepa-review threadmap": "Map a theme in detail",
    "pepa-review place": "Draw a map",
    "pepa-plan outline": "Outline",
    "pepa-plan review": "Check a text: argument",
}
CHAIN_LABEL = "Library run"
# A command that can spend money starts only with an approved cost, whichever page asked for it.
NO_APPROVED_COST = (
    "this run can spend money, so it starts only once its cost is shown. Wait for the cost line, then press Run "
    "again; on an app's own page, enter the most it may spend in dollars (0 for a free run)."
)
# Values a Library step runs with that its estimate before the step leaves out.
NOT_ESTIMATED = [
    "--approve-cost",
    "--wait",
]

ALREADY_GOING = "This run is already going. Open Runs, at the top of the page, to watch it or stop it."
# Values that differ between two starts of the same run: the cost approved and the fresh name its result is kept under.
NOT_THE_RUN_ITSELF = [
    "--approve-cost",
    "--output",
]

JOBS = {}
CHAINS = {}
PROCESSES = {}
WATCHERS = {}
# What each run was started with, as text, by "job" or "chain" and its id, so the same run is not started twice.
STARTED_AS = {"job": {}, "chain": {}}
LOCK = threading.Lock()


# ---- Starting a job ----

def form_flags(command, values):
    """Turn a submitted form into the arguments for one command.

    Raises:
        ValueError: a required value is missing, or a value has the wrong shape.
    """
    positionals = []
    flags = []
    for field in command.fields:
        name = field["name"]
        raw = values.get(name, "").strip()
        if field["type"] == "bool":
            if raw:
                flags.append(name)
            continue
        if not raw:
            if not name.startswith("-"):
                raise ValueError(f"{command.name} needs a value for {name}.")
            continue
        if field["type"] == "int" and not raw.isdigit():
            raise ValueError(f"{name} must be a whole number.")
        if field["type"] == "dollars" and raw != "inf" and not raw.replace(".", "", 1).isdigit():
            raise ValueError(f"{name} must be an amount in dollars, like 2.50.")
        if field["type"] == "choice" and raw not in field["choices"]:
            raise ValueError(f"{name} must be one of {', '.join(field['choices'])}.")
        if name.startswith("-"):
            flags.extend([name, raw])
        else:
            positionals.append(raw)
    return positionals + flags


def asked_of(values, same_as=None):
    """What the user asked one command for: the caller's own account when it gives one, else the values without
    the approved cost and the result's fresh name, which differ between two starts of the same run."""
    if same_as is not None:
        return same_as
    return {name: value for name, value in values.items() if name not in NOT_THE_RUN_ITSELF}


def started_as(parts):
    """What a run is started with, as one text, so two starts of the same run compare equal."""
    return json.dumps(parts, sort_keys=True, default=str)


def same_run_going(kind, wanted):
    """True when a run of this kind ("job" or "chain") started with exactly the same commands, values and papers is still going."""
    records = JOBS if kind == "job" else CHAINS
    with LOCK:
        for run_id, earlier in STARTED_AS[kind].items():
            record = records.get(run_id)
            if earlier == wanted and record is not None and record["status"] == "running":
                return True
    return False


def check_may_start(app_name, command, values, wanted):
    """Refuse a command that can spend money and carries no approved cost, and a run that is already going.

    Raises:
        ValueError: the reason, in plain words.
    """
    for field in command.fields:
        if field["type"] == "dollars" and not values.get(field["name"], "").strip():
            raise ValueError(f"{app_name} {command.name}: {NO_APPROVED_COST}")
    if same_run_going("job", wanted):
        raise ValueError(ALREADY_GOING)


def start_job(app_name, command_name, values, extra_environment=None, about=None):
    """Start one child command in the background and return its job id.

    Args:
        values: submitted form fields, keyed by flag or positional name.
        extra_environment: variables for this run only, such as the list of papers it works on.
        about: what the run chip says of it: "label", "result_url" (the page its result opens on),
            and "chain" (the Library run it is a step of, whose chip entry stands for it); "same_as" is
            what the user asked for, given when the values carry a fresh file name of their own.

    Raises:
        ValueError: the command is unknown, runs only in a terminal, the form is invalid, the run could
            spend without an approved cost, or the same run is already going.
    """
    about = about or {}
    app = get_app(app_name)
    command = get_command(app_name, command_name)
    if app is None or command is None:
        raise ValueError(f"Unknown command: {app_name} {command_name}.")
    if command.kind == "terminal":
        raise ValueError(f"{app_name} {command_name} runs only in a terminal.")
    asked = asked_of(values, about.get("same_as"))
    wanted = started_as([app_name, command_name, asked, extra_environment or {}])
    check_may_start(app_name, command, values, wanted)

    argv = build_argv(command, form_flags(command, values))
    run_environment = dict(ITEM_EVENTS)
    run_environment.update(extra_environment or {})
    environment = job_environment(app_name, run_environment)
    try:
        process = subprocess.Popen(argv, cwd=str(app.path), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=environment, start_new_session=os.name != "nt")
    except OSError as error:
        raise ValueError(f"Could not start {app_name} {command_name}: {error}") from error

    with LOCK:
        job_id = next_id(JOBS)
        JOBS[job_id] = {
            "id": job_id,
            "app": app_name,
            "command": command_name,
            "kind": command.kind,
            "shown": " ".join(argv[2:]),
            "status": "running",
            "started_at": datetime.now().isoformat(timespec="seconds"),
            "started": time.monotonic(),
            "ended": None,
            "exit_code": None,
            "lines": [],
            "partial": "",
            "dismissed": False,
            "label": about.get("label") or RUN_LABELS.get(f"{app_name} {command_name}", f"{app_name} {command_name}"),
            "result_url": about.get("result_url", ""),
            "chain": about.get("chain", ""),
        }
        PROCESSES[job_id] = process
        STARTED_AS["job"][job_id] = wanted
        watcher = threading.Thread(target=watch_job, args=(job_id,), daemon=True)
        WATCHERS[job_id] = watcher
    save_record("job", JOBS[job_id])
    watcher.start()
    return job_id


def add_output(job_id, text):
    """Add printed text to a job's log; a line still waiting for its newline stays unfinished.

    A carriage return starts its line over, as it does in a terminal. A hint to run
    `python manage.py <command>` is shown as the app's own command, which is what works once installed.
    """
    with LOCK:
        job = JOBS[job_id]
        pieces = (job["partial"] + text).split("\n")
        job["partial"] = pieces.pop()
        for piece in pieces:
            line = piece.rstrip("\r").split("\r")[-1]
            job["lines"].append(line.replace("python manage.py ", job["app"] + " "))


def watch_job(job_id):
    """Copy everything a job prints into its log while it runs, then record how it ended.

    Output is read in pieces rather than whole lines, so a question waiting for an answer shows at once.
    """
    process = PROCESSES[job_id]
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    chunk = process.stdout.read1(READ_BYTES)
    while chunk:
        add_output(job_id, decoder.decode(chunk))
        chunk = process.stdout.read1(READ_BYTES)
    exit_code = process.wait()
    try:
        process.stdin.close()
    except OSError:
        pass

    with LOCK:
        job = JOBS[job_id]
        if job["partial"]:
            job["lines"].append(job["partial"])
            job["partial"] = ""
        job["exit_code"] = exit_code
        job["ended"] = time.monotonic()
        if job["status"] == "running" and exit_code == 0:
            job["status"] = "ok"
        elif job["status"] == "running":
            job["status"] = "failed"
    save_record("job", job)


def send_input(job_id, text):
    """Type one line into a running job, as if answering its question in a terminal.

    Raises:
        ValueError: the job is not running, or it no longer reads what is typed.
    """
    with LOCK:
        job = JOBS.get(job_id)
        if job is None or job["status"] != "running":
            raise ValueError("That job is no longer running.")
        job["lines"].append(job["partial"].split("\r")[-1] + text)
        job["partial"] = ""
    process = PROCESSES[job_id]
    try:
        process.stdin.write(text.encode("utf-8") + b"\n")
        process.stdin.flush()
    except (OSError, ValueError) as error:
        raise ValueError("That job no longer reads answers.") from error


# ---- Stopping jobs ----

def cancel_job(job_id):
    """Stop a running job; the child skips its finished work when it runs again."""
    with LOCK:
        job = JOBS.get(job_id)
        if job is None or job["status"] != "running":
            return
        job["status"] = "cancelled"
    end_process_tree(PROCESSES[job_id])


def cancel_chain(chain_id):
    """Stop a Library run: the step working now is stopped and no later step starts, also when the run is between two steps."""
    with LOCK:
        chain = CHAINS.get(chain_id)
        if chain is None or chain["status"] != "running":
            return
        chain["stop_asked"] = True
        working = [step["job_id"] for step in chain["steps"] if step["status"] == "running" and step["job_id"]]
    for job_id in working:
        cancel_job(job_id)


def end_process_tree(process):
    """End a child and every process it started; on Windows the child is often a launcher for the real Python."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
    elif process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=STOP_WAIT_SECONDS)
    except subprocess.TimeoutExpired:
        process.kill()


def stop_all():
    """Cancel every job still running, so quitting the console leaves no child behind."""
    with LOCK:
        running = [job_id for job_id, job in JOBS.items() if job["status"] == "running"]
    for job_id in running:
        cancel_job(job_id)
        WATCHERS[job_id].join(timeout=STOP_WAIT_SECONDS)


# ---- Reading jobs ----

def elapsed_text(record):
    """How long a job or chain has run, or ran: seconds under a minute, otherwise minutes and seconds."""
    end = record["ended"] or time.monotonic()
    seconds = int(end - record["started"])
    if seconds < SECONDS_PER_MINUTE:
        return f"{seconds}s"
    return f"{seconds // SECONDS_PER_MINUTE}m {seconds % SECONDS_PER_MINUTE:02d}s"


def summary_row(job):
    """The fields a jobs list shows for one job, with the last line's status symbols removed."""
    last_line = ""
    for line in reversed(job["lines"]):
        text = line.strip().lstrip("▶✓⚠·✗─ ")
        if text:
            last_line = text
            break
    return {
        "id": job["id"],
        "app": job["app"],
        "command": job["command"],
        "shown": job["shown"],
        "title": job.get("label") or f"{job['app']} {job['command']}",
        "status": job["status"],
        "label": STATUS_LABEL[job["status"]],
        "started_at": started_text(job),
        "elapsed": elapsed_text(job),
        "exit_code": job["exit_code"],
        "last_line": last_line,
    }


def job_summary(job_id):
    """One job's summary, or None when there is no such job."""
    with LOCK:
        job = JOBS.get(job_id)
        if job is None:
            return None
        return summary_row(job)


def job_log(job_id, after):
    """The log lines after a position, the unfinished line, and the job's state, for a live log."""
    with LOCK:
        job = JOBS.get(job_id)
        if job is None:
            return None
        lines = job["lines"][after:]
        waiting_job = job_id if job["status"] == "running" else None
        return {
            "lines": lines,
            "next": after + len(lines),
            "partial": job["partial"].split("\r")[-1],
            "job": waiting_job,
            "status": job["status"],
            "label": STATUS_LABEL[job["status"]],
            "exit_code": job["exit_code"],
            "elapsed": elapsed_text(job),
            "steps": [],
        }


def list_jobs():
    """Every job, newest first."""
    with LOCK:
        rows = [summary_row(job) for job in JOBS.values()]
    rows.reverse()
    return rows


def running_count():
    """How many jobs are working right now, leaving out services that run until stopped."""
    with LOCK:
        working = [job for job in JOBS.values() if job["status"] == "running" and job["kind"] != "service"]
    return len(working)


def json_reply(app_name, command_name, flags, extra_environment=None):
    """Run a command that prints one JSON line and stops soon after, and return what it printed.

    Returns:
        the printed dict or list, or {"no_reply": why} in plain words when the command gave none.
    """
    app = get_app(app_name)
    argv = build_argv(get_command(app_name, command_name), flags)
    environment = job_environment(app_name, extra_environment)
    try:
        done = subprocess.run(argv, cwd=str(app.path), env=environment, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=ESTIMATE_SECONDS)
    except subprocess.TimeoutExpired:
        return {"no_reply": f"{app_name} did not answer within {ESTIMATE_SECONDS // 60} minutes."}
    for line in reversed(done.stdout.splitlines()):
        if line.startswith("{") or line.startswith("["):
            return json.loads(line)
    for line in reversed(done.stderr.splitlines()):
        said = line.strip().lstrip(STATUS_SYMBOLS).strip()
        if said:
            return {"no_reply": f"{app_name}: {said}"}
    return {"no_reply": f"{app_name} stopped without an answer (exit code {done.returncode})."}


def latest_job(app_name, command_name):
    """The newest job for one command, running or not, or None."""
    for row in list_jobs():
        if row["app"] == app_name and row["command"] == command_name:
            return row
    return None


def shown_job(app_name, command_name):
    """The newest job for one command that its page still shows: not stopped and not closed."""
    row = latest_job(app_name, command_name)
    if row is None or row["status"] == "cancelled" or JOBS[row["id"]]["dismissed"]:
        return None
    return row


def shown_job_writing(app_name, command_name, name):
    """The newest job for one command that its page still shows and that writes the file `name`, or None; an empty name has none."""
    if not name:
        return None
    job = shown_job(app_name, command_name)
    if job is None or name not in job["shown"]:
        return None
    return job


def item_count(lines):
    """How far a run's own item list has got, such as "37 of 99", from the item events in its log, or "" without any."""
    total = 0
    finished = 0
    for line in lines:
        if not line.startswith(ITEM_PREFIX):
            continue
        state = line[len(ITEM_PREFIX):].partition(" | ")[0]
        if state == "total":
            total = int(line[len(ITEM_PREFIX):].split(" | ")[1] or 0)
            finished = 0
        elif state in ("ok", "failed"):
            finished += 1
    if not total:
        return ""
    return f"{finished:,} of {total:,}"


def last_words(lines):
    """A run's latest plain line, without status symbols or item events, for the run chip."""
    for line in reversed(lines):
        text = line.strip().lstrip(STATUS_SYMBOLS + "─ ").strip()
        if text and not line.startswith(ITEM_PREFIX):
            return text
    return ""


def stop_address(kind, record):
    """Where the page posts to stop a run that is going, a job or a whole Library run; "" when it is not running."""
    if record["status"] != "running":
        return ""
    if kind == "job":
        return f"/jobs/{record['id']}/cancel"
    return f"/chains/{record['id']}/cancel"


def run_row(kind, record, lines):
    """One run as the run chip and the run window list it; a Library run also names its steps, to tell two apart."""
    url_part = "jobs" if kind == "job" else "chains"
    step_labels = [step["label"] for step in record.get("steps", [])]
    return {
        "kind": kind,
        "id": record["id"],
        "label": record.get("label") or CHAIN_LABEL,
        "steps": ", ".join(step_labels),
        "stop_url": stop_address(kind, record),
        "status": record["status"],
        "status_label": STATUS_LABEL[record["status"]],
        "count": item_count(lines),
        "now": last_words(lines),
        "result_url": record.get("result_url", ""),
        "panel_url": f"/runs/{kind}/{record['id']}/panel",
        "close_url": f"/{url_part}/{record['id']}/dismiss",
    }


def chain_lines(chain):
    """Every log line of a Library run, its steps' lines one after another; the caller holds LOCK."""
    lines = []
    for step in chain["steps"]:
        if step["job_id"] in JOBS:
            lines.extend(JOBS[step["job_id"]]["lines"])
    return lines


def run_rows():
    """Every run the chip shows, newest first: those running, and those that ended in this session and are not closed.

    A job that is a step of a Library run is shown through that run.
    """
    rows = []
    with LOCK:
        for chain in CHAINS.values():
            if chain["dismissed"] or chain["started"] == 0.0:
                continue
            rows.append(run_row("chain", chain, chain_lines(chain)))
        for job in JOBS.values():
            if job["dismissed"] or job.get("chain") or job["kind"] == "service" or job["started"] == 0.0:
                continue
            rows.append(run_row("job", job, job["lines"]))
    rows.sort(key=lambda row: (row["status"] != "running", -int(row["id"])))
    return rows


def shown_chain():
    """The newest Library run the Library still shows: not closed."""
    with LOCK:
        if not CHAINS:
            return None
        newest = max(CHAINS, key=int)
        chain = CHAINS[newest]
        if chain["dismissed"]:
            return None
        return chain_row(chain)


def dismiss(kind, record_id):
    """Close a finished job or Library run, so its page stops showing it, also after a restart."""
    records = {"job": JOBS, "chain": CHAINS}[kind]
    with LOCK:
        record = records.get(record_id)
        if record is None or record["status"] == "running":
            return
        record["dismissed"] = True
    save_record(kind, record)


# ---- Chains ----

def start_chain(steps):
    """Run several commands one after another in the background and return the chain id.

    Raises:
        ValueError: a Library run with the same steps, settings and papers is still going.
    """
    planned = []
    same = []
    for step in steps:
        asked = asked_of(step.get("values", {}))
        same.append([step["app"], step["command"], asked, step.get("only"), step.get("environment", {})])
    wanted = started_as(same)
    if same_run_going("chain", wanted):
        raise ValueError(ALREADY_GOING)
    for step in steps:
        planned.append({
            "app": step["app"],
            "command": step["command"],
            "label": step["label"],
            "values": step.get("values", {}),
            "only": step.get("only"),
            "environment": step.get("environment", {}),
            "job_id": None,
            "status": "waiting",
            "error": "",
        })
    with LOCK:
        chain_id = next_id(CHAINS)
        CHAINS[chain_id] = {
            "id": chain_id,
            "status": "running",
            "started_at": datetime.now().isoformat(timespec="seconds"),
            "started": time.monotonic(),
            "ended": None,
            "steps": planned,
            "question": "",
            "asking": None,
            "dismissed": False,
        }
        STARTED_AS["chain"][chain_id] = wanted
    threading.Thread(target=run_chain, args=(chain_id,), daemon=True).start()
    return chain_id


def continue_chain(chain_id, approve):
    """Run a paused, failed or stopped Library run again from its first unfinished step, for the same papers.

    With `approve`, the step that paused may spend up to the cost it asked about.

    Raises:
        ValueError: there is no such run, or it is not waiting to go on.
    """
    with LOCK:
        chain = CHAINS.get(chain_id)
        if chain is None or chain["status"] not in CONTINUABLE:
            raise ValueError("That run is not waiting to go on.")
        for step in chain["steps"]:
            if step["status"] == "paused" and approve and chain.get("asking"):
                step["values"]["--approve-cost"] = f"{math.ceil(chain['asking'] * 100) / 100:.2f}"
            if step["status"] != "ok":
                step["status"] = "waiting"
                step["error"] = ""
                step["job_id"] = None
        chain["status"] = "running"
        chain["stop_asked"] = False
        chain["question"] = ""
        chain["asking"] = None
        chain["dismissed"] = False
        chain["started"] = time.monotonic() - (chain["ended"] - chain["started"])
        chain["ended"] = None
    threading.Thread(target=run_chain, args=(chain_id,), daemon=True).start()


def step_dollars(estimate):
    """What a worker's estimate says a step costs: Summarise's usual way of running, else its dollars, else the paid title search's ceiling."""
    if "cost" in estimate:
        return estimate["cost"][estimate["auto"]]
    if "dollars" in estimate:
        return estimate["dollars"]
    return estimate.get("paid_upto")


def cost_question(step, extra):
    """What to ask before a paid step whose estimate now tops the amount approved, or None to go ahead.

    The steps before it can add papers, such as a book prepared into chapters. A step approved
    without a ceiling goes ahead without asking.
    """
    approved = step["values"].get("--approve-cost", "")
    if not approved or approved == "inf":
        return None
    asked = {}
    for name, value in step["values"].items():
        if name not in NOT_ESTIMATED:
            asked[name] = value
    flags = form_flags(get_command(step["app"], step["command"]), asked) + ["--estimate"]
    estimate = json_reply(step["app"], step["command"], flags, extra)
    if "no_reply" in estimate:
        return None
    cost = step_dollars(estimate)
    if cost is None or cost <= float(approved):
        return None
    items = f"{estimate['papers']:,} items"
    if estimate["papers"] == 1:
        items = "1 item"
    text = f"{step['label']} waits for you: {items} would cost about ${cost:.2f} at list price, more than the ${float(approved):.2f} approved."
    return {"cost": cost, "text": text}


def run_step(chain_id, number):
    """Run step `number` of a Library run to its end and return how it ended: "ok", "paused", "failed" or "cancelled".

    A step that cannot be prepared or started is marked failed and says why.
    """
    step = CHAINS[chain_id]["steps"][number]
    try:
        extra = dict(step.get("environment", {}))
        if step["only"] is not None:
            extra["PEPA_ONLY_FILE"] = str(paths.only_list_for(step["app"], step["only"], f"chain{chain_id}"))
        question = cost_question(step, extra)
    except (OSError, ValueError, KeyError) as error:
        with LOCK:
            step["status"] = "failed"
            step["error"] = f"Could not start: {error}"
        return "failed"
    if CHAINS[chain_id].get("stop_asked"):
        with LOCK:
            step["status"] = "cancelled"
        return "cancelled"
    if question is not None:
        with LOCK:
            step["status"] = "paused"
            CHAINS[chain_id]["question"] = question["text"]
            CHAINS[chain_id]["asking"] = question["cost"]
        return "paused"
    try:
        job_id = start_job(step["app"], step["command"], step["values"], extra, {"label": step["label"], "chain": chain_id})
    except ValueError as error:
        with LOCK:
            step["status"] = "failed"
            step["error"] = str(error)
        return "failed"
    with LOCK:
        step["job_id"] = job_id
        step["status"] = "running"
    if CHAINS[chain_id].get("stop_asked"):
        cancel_job(job_id)
    save_record("chain", CHAINS[chain_id])
    WATCHERS[job_id].join()
    with LOCK:
        step["status"] = JOBS[job_id]["status"]
    return step["status"]


def run_chain(chain_id):
    """Start each unfinished step once the one before it has succeeded; any other ending skips the rest.

    A paid step that would now cost more than approved pauses the run, and the steps after it wait, until the user approves or closes it.
    """
    outcome = "ok"
    save_record("chain", CHAINS[chain_id])
    for number, step in enumerate(CHAINS[chain_id]["steps"]):
        if step["status"] == "ok" or outcome == "paused":
            continue
        if outcome != "ok":
            with LOCK:
                step["status"] = "skipped"
            continue
        outcome = run_step(chain_id, number)
    with LOCK:
        CHAINS[chain_id]["status"] = outcome
        CHAINS[chain_id]["ended"] = time.monotonic()
    save_record("chain", CHAINS[chain_id])


def chain_row(chain):
    """The fields a page shows for one Library run, with a copy of its steps."""
    return {
        "id": chain["id"],
        "status": chain["status"],
        "label": STATUS_LABEL[chain["status"]],
        "started_at": started_text(chain),
        "elapsed": elapsed_text(chain),
        "steps": [dict(step) for step in chain["steps"]],
        "question": chain.get("question", ""),
        "asking": chain.get("asking"),
        "can_continue": chain["status"] in CONTINUABLE,
    }


def chain_summary(chain_id):
    """One pipeline run's summary, or None when there is no such run."""
    with LOCK:
        chain = CHAINS.get(chain_id)
        if chain is None:
            return None
        return chain_row(chain)


def chain_log(chain_id, after):
    """A pipeline run's log after a position: each started step's heading, then its job's lines.

    Only the running step still grows, and it is always the last one, so a position stays valid.
    """
    with LOCK:
        chain = CHAINS.get(chain_id)
        if chain is None:
            return None
        lines = []
        running_job = None
        for step in chain["steps"]:
            if step["status"] in ("waiting", "skipped"):
                continue
            if lines:
                lines.append("")
            lines.append(f"── {step['label']}")
            if step["job_id"] is None:
                lines.append(step["error"])
                continue
            job = JOBS.get(step["job_id"])
            if job is None:
                continue
            lines.extend(job["lines"])
            if job["status"] == "running":
                running_job = job

        new_lines = lines[after:]
        row = chain_row(chain)
        return {
            "lines": new_lines,
            "next": after + len(new_lines),
            "partial": running_job["partial"].split("\r")[-1] if running_job else "",
            "job": running_job["id"] if running_job else None,
            "status": row["status"],
            "label": row["label"],
            "exit_code": None,
            "elapsed": row["elapsed"],
            "steps": row["steps"],
            "question": row["question"],
            "asking": row["asking"],
            "can_continue": row["can_continue"],
        }


# ---- History ----

def next_id(records):
    """The id after the highest one in use, so ids read back from disk are never reused."""
    numbers = [int(key) for key in records]
    return str(max(numbers, default=0) + 1)


def started_text(record):
    """When a job or Library run started: the time for today, the day and time before that."""
    started = datetime.fromisoformat(record["started_at"])
    if started.date() == datetime.now().date():
        return started.strftime(CLOCK_FORMAT)
    return started.strftime(DAY_FORMAT).lstrip("0")


def history_folder():
    """Where finished jobs are kept: beside the key store, outside the workspace."""
    return SETTINGS["keys_file"].parent / HISTORY_FOLDER_NAME


def save_record(kind, record):
    """Keep a finished job or Library run on disk, so the Jobs page still lists it after a restart."""
    with LOCK:
        kept = dict(record)
        kept["seconds"] = int((record["ended"] or time.monotonic()) - record["started"])
        if kind == "chain":
            kept["steps"] = [dict(step) for step in record["steps"]]
    kept.pop("started")
    kept.pop("ended")
    try:
        paths.write_json(history_folder() / f"{kind}-{record['id']}.json", kept)
    except OSError:
        return


def keep_days():
    """How many days finished jobs are kept: the user's choice on the Jobs page, else 30."""
    path = SETTINGS["keys_file"].parent / HISTORY_SETTING_FILE_NAME
    try:
        days = json.loads(path.read_text(encoding="utf-8"))["keep_days"]
    except (OSError, ValueError, KeyError):
        return KEEP_DAYS
    if days not in KEEP_CHOICES:
        return KEEP_DAYS
    return days


def set_keep_days(days):
    """Remember how long finished jobs are kept, and forget the ones already older than that.

    Raises:
        ValueError: the number of days is not one of the choices.
    """
    if days not in KEEP_CHOICES:
        raise ValueError("Pick one of the choices for how long jobs are kept.")
    paths.write_json(SETTINGS["keys_file"].parent / HISTORY_SETTING_FILE_NAME, {"keep_days": days})
    forget_old_jobs()


def forget_old_jobs():
    """Drop finished jobs and Library runs that started before the kept days, from the page and from disk."""
    days = keep_days()
    if days == 0:
        return
    oldest = datetime.now() - timedelta(days=days)
    records = {"job": JOBS, "chain": CHAINS}
    for kind, kept in records.items():
        with LOCK:
            old_ids = [record_id for record_id, record in kept.items() if record["status"] != "running" and datetime.fromisoformat(record["started_at"]) < oldest]
            for record_id in old_ids:
                del kept[record_id]
        for record_id in old_ids:
            (history_folder() / f"{kind}-{record_id}.json").unlink(missing_ok=True)


def load_history():
    """Read back the jobs and Library runs kept on disk, oldest first.

    Read-back jobs count as closed, so their pages do not show last week's log. A Library run the user
    did not close stays on the Library to go on; one still running when the console quit counts as stopped.
    """
    folder = history_folder()
    if not folder.is_dir():
        return
    records = {"job": JOBS, "chain": CHAINS}
    saved = sorted(folder.glob("*.json"), key=lambda path: int(path.stem.partition("-")[2]))
    for path in saved:
        kind = path.stem.partition("-")[0]
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        record["started"] = 0.0
        record["ended"] = float(record.pop("seconds"))
        if record["status"] == "running":
            record["status"] = "cancelled"
        if kind == "job":
            record["dismissed"] = True
        records[kind][record["id"]] = record
    forget_old_jobs()
