"""Read the latest local 3080 endurance log, including a partial session after a crash."""
import argparse
from collections import Counter
import json
import time

from touchdesigner.exhibition_monitor import LOGS, FORMAT, APPROVAL, HOURS, require


def records(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.endswith("\n"):
                # Concurrent writer or interrupted final record. Never count it.
                break
            yield json.loads(line)


def summarize(rows, now):
    rows = iter(rows)
    header = next(rows, {})
    require(header.get("event") == "start" and header.get("format") == FORMAT
            and header.get("approval") == APPROVAL, "Wrong exhibition observation")
    counts = Counter()
    first = {}
    active = set()
    previous = last_story = None
    seen = {}
    stop = None
    playing_time = 0
    peak_difference = None
    last_sample = None
    last = header
    resident = []
    advances = [0, 0]
    no_clock = no_cook = None
    whole = False

    def flag(issue, present):
        if present:
            if issue not in active:
                first.setdefault(issue, round(last["elapsed"], 1))
                counts[issue] += 1
                active.add(issue)
        else:
            active.discard(issue)

    for row in rows:
        gap = row["elapsed"] - last["elapsed"]
        require(stop is None and gap >= 0, "Invalid session timing")
        last = row
        flag("missing_samples", gap > 10)
        if row["event"] == "stop":
            stop = row["reason"]
            break
        require(row["event"] == "sample", "Invalid observer entry")
        last_sample = row
        counts["samples"] += 1
        if row["working_set_mib"] is not None:
            resident.append(row["working_set_mib"])
        flag("play_state_mismatch", row["playing"] != row["clock_playing"])
        if not row["playing"] or not row["clock_playing"] or gap > 10:
            previous = last_story = no_clock = no_cook = None
            whole = False
            seen.clear()
            if not row["playing"] or not row["clock_playing"]:
                continue
        t = row["elapsed"]
        if previous is not None:
            playing_time += gap
            if previous["clock_ms"] != row["clock_ms"]:
                no_clock = t
            changed = [a is not None and b is not None and b > a
                       for a, b in zip(previous["cooks"], row["cooks"])]
            if any(changed):
                no_cook = t
            for i, cooked in enumerate(changed):
                advances[i] += int(cooked)
        else:
            no_clock = no_cook = t
        previous = row
        flag("clock_stalled", t - no_clock >= 10)
        flag("no_output_cook_observed", t - no_cook >= 30)
        flag("audio_disabled", not row["audio"])
        flag("adapter_unavailable", not row["connected"])
        difference = None
        if row["controller_ms"] is not None:
            difference = abs(row["controller_ms"] - row["clock_ms"])
            peak_difference = max(peak_difference or 0, difference)
            counts["clock_comparisons"] += 1
        flag("controller_lag", not row["enabled"] or difference is None or difference > 1000)
        flag("prompt_missing", row["prompt_layers"] not in (1, 2))
        if row["lead"]:
            continue
        size = 135 if row["shuffle"] else 136
        entering = last_story is None or (row["slot"], row["cycle"], row["shuffle"]) != (
            last_story["slot"], last_story["cycle"], last_story["shuffle"])
        if last_story is not None:
            if entering:
                advance = last_story["remaining_ms"] + row["local_ms"]
            else:
                advance = row["local_ms"] - last_story["local_ms"]
            jump = (row["shuffle"] != last_story["shuffle"] or
                    abs(advance - 1000 * (t - last_story["elapsed"])) > 2000)
            flag("seek_or_clock_discontinuity", jump)
            if jump:
                whole = False
        if entering:
            if last_story is not None:
                wrap = (last_story["slot"] == size - 1 and row["slot"] == 0
                        and row["cycle"] == last_story["cycle"] + 1)
                sequential = (row["slot"] == last_story["slot"] + 1
                              and row["cycle"] == last_story["cycle"])
                flag("order_change", not (wrap or sequential))
                if wrap:
                    counts["wraps"] += 1
                    if whole and len(seen) == size:
                        counts["complete_orders"] += 1
                    flag("seed_not_advanced", row["random"] and last_story["random"]
                         and row["seed_generation"] == last_story["seed_generation"])
                elif sequential:
                    counts["joins"] += 1
                else:
                    whole = False
            if row["slot"] == 0 or (last_story and row["cycle"] != last_story["cycle"]):
                whole = row["slot"] == 0 and 0 <= row["local_ms"] <= 3000
                seen.clear()
            key = row["history"] if row["shuffle"] else row["chapter"]
            flag("repeat_in_order", key in seen)
            seen[key] = row["slot"]
        last_story = row

    age = max(0, now - last["wall"])
    state = stop or ("stale_or_interrupted" if age > 15 else "observing")
    # The wall timer runs even while the player is paused. Never infer a
    # successful playback test (or human approval) from reaching its limit.
    coverage = {"manual": "stopped_early", "observer_error": "interrupted",
                "stale_or_interrupted": "interrupted", "observing": "in_progress",
                "limit": "timer_elapsed"}[state]
    return {
        "state": state, "coverage": coverage, "timer_hours": header.get("hours", HOURS),
        "elapsed_seconds": round(last["elapsed"], 1), "samples": counts["samples"],
        "last_sample_age_seconds": round(max(0, now - last_sample["wall"]), 1) if last_sample else None,
        "clock_comparisons": counts["clock_comparisons"], "max_clock_difference_ms": peak_difference,
        "observed_play_seconds": round(playing_time, 1), "story_changes": counts["joins"],
        "loop_changes": counts["wraps"], "complete_orders_observed": counts["complete_orders"],
        "output_cook_advances": advances,
        "td_working_set_mib": ({"first": resident[0], "last": resident[-1], "peak": max(resident)}
                               if resident else None),
        "flags": {name: dict(occurrences=counts[name], first_at_seconds=at) for name, at in first.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", help="One session-*.jsonl filename inside the exhibition log folder")
    args = parser.parse_args()
    files = sorted(p for p in LOGS.glob("session-*.jsonl")
                   if p.resolve() == p and p.is_file() and (not args.session or p.name == args.session))
    if not files:
        parser.error("No matching exhibition log. Start the observer in the exhibition Textport first.")
    latest = files[-1]
    print(json.dumps({"session": latest.name, **summarize(records(latest), time.time())}, indent=2))


if __name__ == "__main__":
    main()
