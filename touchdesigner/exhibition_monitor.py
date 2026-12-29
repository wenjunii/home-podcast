"""Opt-in, process-local observation of the approved 3080 exhibition. No operator writes."""
from datetime import datetime, timezone
import ctypes as c
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work/storytelling-real-december"
EDITION = WORK / "audience-index/exhibition-136-3080-v1"
LOGS = WORK / "exhibition-stability"
TOE = "recovered-exhibition-1.toe"
APPROVAL = "2edf7a91082049037609507dcaa8d12eb6dd45383b87ee9b5e70cc60c7f8e296"
OWNER = "/project1/podcast_visualizer"
OUTPUTS = ("StreamDiffusionTD/out1", "StreamDiffusionTD2/out1")
SLOT = "_recovered_homes_3080_exhibition_watch"
FORMAT = "rh-3080-exhibition-watch-v1"
HOURS = 8


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify_files():
    def pinned(name, digest):
        file = EDITION / name
        require(file.resolve(strict=True) == file, "Redirected exhibition path")
        data = file.read_bytes()
        require(hashlib.sha256(data).hexdigest() == digest, "Use the approved 3080 exhibition files.")
        return data

    approval = json.loads(pinned("live-approval.json", APPROVAL))
    receipt = json.loads(pinned("verification.json", approval["native_receipt_sha256"]))
    for name in (TOE, "playlist.json", "exhibition_41_controller.py", "exhibition_41.py"):
        pinned(name, receipt["files"][name])


class Counters(c.Structure):
    # PROCESS_MEMORY_COUNTERS starts with two DWORDs and eight SIZE_T values.
    _fields_ = [("size", c.c_uint32), ("faults", c.c_uint32), ("values", c.c_size_t * 8)]


def working_set_mib():
    """Current TD resident memory, not GPU VRAM or a machine-wide measurement."""
    if sys.platform != "win32":
        return None
    try:
        counters = Counters()
        counters.size = c.sizeof(counters)
        if c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(-1), c.byref(counters), counters.size):
            return round(counters.values[1] / 1048576, 1)
    except (AttributeError, OSError):
        pass
    return None


def cook_stamp(owner, path):
    top = owner.op(path)
    try:
        value = int(top.cookAbsFrame) if top is not None and top.isTOP else 0
        return value if value > 0 else None
    except (AttributeError, ValueError, TypeError, OverflowError):
        return None


def guard(app, project, op):
    require(str(app.build) == "2025.32820" and str(project.name) == TOE
            and Path(project.folder).resolve() == EDITION, "Open the approved 3080 exhibition only.")
    owner = op(OWNER)
    control = owner.op("show_control")
    require(str(control.par.Runtimeprofile.eval()) == "3080_safe" and not control.par.Livevariations.eval()
            and Path(owner.par.Controllermodule.eval()).resolve() == EDITION / "exhibition_41_controller.py",
            "The approved offline controller is required.")
    # Do not call get_controller(): it can initialize or reload a player.
    current = getattr(owner.op("execute_callbacks").module, "_CONTROLLER", None)
    require(current is not None and current.owner_comp == owner and len(current.sequencer.stories) == 136,
            "Wait for the exhibition controller to load.")
    return owner, control, current


def observe(owner, control, current, timeline):
    q = current.route
    ms = round(1000 * float(owner.par.Playheadsec.eval()))
    story = current.sequencer.stories[q.current]
    table = owner.op("status_out")
    connection = table["streamdiffusion", 1]
    # Only numbers and flags. Never log story text, prompts, server paths or operator messages.
    return dict(playing=bool(control.par.Play.eval()), clock_playing=bool(timeline.par.play.eval()),
                enabled=bool(owner.par.Enabled.eval()), audio=bool(owner.par.Audioenabled.eval()),
                clock_ms=ms, controller_ms=current.last_playhead_ms,
                local_ms=ms - story["start_ms"], remaining_ms=story["end_ms"] - ms,
                shuffle=bool(q.shuffle), cycle=q.cycle, slot=q.position, lead=bool(q.lead),
                chapter=q.current + 1, history=q.groups[q.cards[q.current]["source"]][0] + 1,
                seed_generation=current.seed_generation, random=bool(control.par.Randomseeds.eval()),
                connected=connection is not None and str(connection.val).split(":")[0] == "connected",
                prompt_layers=max(0, owner.op("prompt_out").numRows - 1),
                cooks=[cook_stamp(owner, path) for path in OUTPUTS], working_set_mib=working_set_mib())


class Session:
    def __init__(self, app, project, op, run, path):
        self.app, self.project, self.op, self.run = app, project, op, run
        self.path = path
        self.started = time.monotonic()
        self.active = True
        self.file = path.open("x", encoding="utf-8")
        self.emit("start", format=FORMAT, approval=APPROVAL, hours=HOURS)

    def emit(self, event, **values):
        row = dict(event=event, elapsed=round(time.monotonic() - self.started, 3),
                   wall=time.time(), **values)
        self.file.write(json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n")
        self.file.flush()

    def stop(self, reason="manual"):
        if not self.active:
            return
        self.active = False
        try:
            self.emit("stop", reason=reason if reason in ("manual", "limit", "observer_error") else "manual")
        finally:
            self.file.close()
            if getattr(sys, SLOT, None) is self:
                delattr(sys, SLOT)
        print("Exhibition observation stopped:", reason, self.path)

    def poll(self):
        if not self.active:
            return
        try:
            if time.monotonic() - self.started >= HOURS * 3600:
                self.stop("limit")
                return
            owner, control, current = guard(self.app, self.project, self.op)
            self.emit("sample", **observe(owner, control, current, self.op("/local/time")))
            # Independent of playback pause. Exactly one delayed callback is pending.
            self.run("args[0]()", self.poll, delayMilliSeconds=1000, wallTime=True,
                     delayRef=self.op.TDResources, group=SLOT)
        except Exception:
            self.stop("observer_error")
            raise


def start(app, project, op, run):
    require(getattr(sys, SLOT, None) is None, "An exhibition observer is already running.")
    guard(app, project, op)
    verify_files()
    require(LOGS.resolve() == LOGS, "Redirected observation folder")
    LOGS.mkdir(exist_ok=True)
    path = LOGS / datetime.now(timezone.utc).strftime("session-%Y%m%dT%H%M%S%fZ.jsonl")
    session = Session(app, project, op, run, path)
    setattr(sys, SLOT, session)
    session.poll()
    print("Exhibition observation running for up to eight hours:", path)
    return session
