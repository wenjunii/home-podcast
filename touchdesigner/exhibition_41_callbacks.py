"""Embedded Playlist parameter DAT for the isolated 3080 project."""
import math


def controller():
    control = parent()
    if (str(app.build) != "2025.32820" or str(project.name) != "recovered-exhibition-1.toe"
            or str(control.par.Runtimeprofile.eval()) != "3080_safe" or control.par.Livevariations.eval()):
        raise RuntimeError("Use the separate offline 3080 exhibition project.")
    return control.parent().op("execute_callbacks").module.get_controller()


def jump_story(index):
    current = controller()
    current.route.choose(index)
    row = current.sequencer.stories[index]
    op("/project1").time.frame = math.ceil(row["start_ms"] * project.cookRate / 1000) + 1
    op("/local/time").par.play = bool(parent().par.Play.eval())
    current.update(float(current.owner_comp.par.Playheadsec.eval()))


def navigate(delta):
    current = controller()
    q = current.route
    dest = q.position + delta
    if not 0 <= dest < len(q.order):
        if not parent().par.Loopplaylist.eval():
            return
        if delta > 0:
            q.advance(True)
            current.advance_seed_loop()
            dest = 0
        else:
            dest = len(q.order) - 1
    jump_story(q.order[dest])


def onValueChange(par, prev):
    if par.name == "Storychoice":
        jump_story(int(str(par.eval()).removeprefix("story")) - 1)
    elif par.name == "Exhibition":
        q = controller().route
        if not q.lead and q.shuffle != bool(par.eval()):
            q.reset(bool(par.eval()), q.current)


def onPulse(par):
    if par.name == "Nextstory":
        navigate(1)
    elif par.name == "Previousstory":
        navigate(-1)
    elif par.name == "Shuffleagain":
        q = controller().route
        if q.shuffle:
            q.reshuffle()
    elif par.name == "Restartplaylist":
        parent().par.Play = False
        current = controller()
        current.advance_seed_loop()
        current.route.cycle = 0
        current.route.reset(bool(parent().par.Exhibition.eval()))
        jump_story(current.route.current)
