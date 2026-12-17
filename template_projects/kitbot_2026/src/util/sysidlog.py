from wpilib.sysid import State


def sysIdStateToStr(state: State) -> str:
    stateMap = {
        State.QUASISTATIC_FORWARD: "quasistatic-forward",
        State.QUASISTATIC_REVERSE: "quasistatic-reverse",
        State.DYNAMIC_FORWARD: "dynamic-forward",
        State.DYNAMIC_REVERSE: "dynamic-reverse",
        State.NONE: "none",
    }
    return stateMap.get(state, "none")
