"""Bounded 3080 sampler rehearsal; embedded only in the disposable .toe copy."""

# Defined from the pinned sampler clock by the offline builder. No TD operators
# are resolved at import time; the approved main sampler never loads this code.
_REHEARSAL_BOOKMARKS = {}
_REHEARSAL_OUTPUTS = ("StreamDiffusionTD/out1", "StreamDiffusionTD2/out1")
_REHEARSAL_STATE = "rh_sampler_rehearsal"
_REHEARSAL_STEP_LIMIT_MS = 1000


def rehearsal_clock_step(window, state, clock_ms, playing, loop_enabled):
    """Observe a timeline-locked excerpt without simulating a loop or seeking across it."""
    if state["phase"] in {"complete", "left window", "loop disabled"}:
        return False
    last = state["last_ms"]
    state["last_ms"] = clock_ms
    delta = clock_ms - last
    if window["wrap"] and not loop_enabled:
        state["phase"] = "loop disabled"
        return False
    if (window["wrap"] and not state["wrapped"] and delta < 0
            and playing and last >= window["seek_ms"]):
        distance = delta + window["join_ms"]
        # The saved 60 fps end frame may round slightly past the WAV end.
        if -25 <= distance <= _REHEARSAL_STEP_LIMIT_MS:
            state["wrapped"] = True
            delta = max(0, distance)
    offset = clock_ms if state["wrapped"] else clock_ms - window["join_ms"]
    state["offset_ms"] = offset
    if (delta < 0 or delta > _REHEARSAL_STEP_LIMIT_MS
            or clock_ms < 0 or (not state["wrapped"] and clock_ms < window["seek_ms"] - 25)):
        state["phase"] = "left window"
        return False
    if offset >= window["after_ms"]:
        state["phase"] = "complete"
        return playing
    if not playing:
        state["phase"] = "paused before cue" if offset < 0 else "paused after cue"
    elif offset >= 0:
        state["phase"] = "after cue"
    elif window.get("gap_ms") and offset >= -window["gap_ms"]:
        state["phase"] = "one-second story gap"
    else:
        state["phase"] = "approaching cue"
    return False


def rehearsal_output_step(state, stamp, *, after_cue):
    """Count observed cook-frame changes, not renderer frames or new pixels."""
    if stamp is None or stamp < 0:
        return "unobserved"
    previous = state["last"]
    state["last"] = stamp
    if previous is not None and stamp > previous:
        state["advances"] += 1
        if after_cue:
            state["after"] += 1
    return (f"abs cook frame {stamp}; observed changes {state['advances']}; "
            f"at/after cue {state['after']}")


def _rehearsal_stamp(owner, path):
    top = owner.op(path)
    if top is None or not top.isTOP:
        return None
    # Passive TOP metadata: no parameter writes, cook(), or GPU pixel readback.
    try:
        stamp = int(top.cookAbsFrame)
        return stamp if stamp > 0 else None
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None


def cancel_rehearsal(owner):
    owner.unstore(_REHEARSAL_STATE)


def arm_rehearsal(key):
    owner, control = _rig()
    current = controller()
    window = _REHEARSAL_BOOKMARKS[key]
    time = op("/local/time")
    control.par.Play = False
    time.par.play = False
    if window["wrap"]:
        control.par.Loopplaylist = True
        configure_loop()
    current.advance_seed_loop()
    op("/project1").time.frame = (window["seek_ms"] * int(project.cookRate) + 999) // 1000 + 1
    clock = float(owner.par.Playheadsec.eval())
    current.update(clock)
    owner.store(_REHEARSAL_STATE, {"key": key, "last_ms": round(clock * 1000),
        "phase": "armed; press Play", "offset_ms": round(clock * 1000) - window["join_ms"],
        "wrapped": False, "outputs": {path: {"last": _rehearsal_stamp(owner, path), "advances": 0, "after": 0}
                                     for path in _REHEARSAL_OUTPUTS}})


def sample_rehearsal(owner):
    state = owner.fetch(_REHEARSAL_STATE, None, search=False)
    if state is None or not owner.par.Enabled.eval():
        return
    control = owner.op("show_control")
    if control.par.Livevariations.eval() or str(control.par.Runtimeprofile.eval()) != "3080_safe":
        cancel_rehearsal(owner)
        return
    window = _REHEARSAL_BOOKMARKS[state["key"]]
    clock = round(float(owner.par.Playheadsec.eval()) * 1000)
    playing = bool(op("/local/time").par.play.eval())
    was_running = state["phase"] not in {"complete", "left window", "loop disabled"}
    pause = rehearsal_clock_step(window, state, clock, playing, bool(control.par.Loopplaylist.eval()))
    if pause:
        control.par.Play = False
        op("/local/time").par.play = False
    # The main controller writes status_out at frame start. Append after the
    # TOPs have cooked; leave its existing cue and blend rows unchanged.
    table = owner.op("status_out")
    table.appendRow(["rehearsal", window["label"]])
    table.appendRow(["rehearsal_phase", state["phase"]])
    table.appendRow(["rehearsal_locked_audio_ms", clock])
    table.appendRow(["rehearsal_cue_offset_ms", state["offset_ms"]])
    table.appendRow(["rehearsal_audio_source", str(owner.par.Audiosource.eval())])
    for path, stats in state["outputs"].items():
        if was_running:
            stats["report"] = rehearsal_output_step(stats, _rehearsal_stamp(owner, path),
                after_cue=state["offset_ms"] >= 0 and state["phase"] != "left window")
        table.appendRow([f"rehearsal_{path}", stats.get("report", "unobserved")])
