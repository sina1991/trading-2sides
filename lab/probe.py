"""Connection-only commissioning of Direct. The worker only receives 'probe'."""
from .app import main
from .broker import Direct, call, ProbeFailure


def observe(i, role, credentials, op, params):
    if op != "snapshot" or params:
        raise ValueError("connection test only")
    result = call(i, role, credentials, "probe", {})
    failure = result.get("failure")
    if failure == "INIT":
        code = result.get("code")
        if type(code) is int and -100000 <= code <= 0:
            raise ProbeFailure(f"MT5_INIT {code}")
    if failure in ("TERMINAL_MISSING", "TERMINAL_OFFLINE", "NO_ACCOUNT", "IDENTITY_MISMATCH"):
        raise ProbeFailure(failure)
    return result


class Probe(Direct):
    probe = True

    def __init__(self, path, key):
        super().__init__(path, key, transport=observe)

    def start(self, *args, **kwargs):
        raise ValueError("connection test only")

    def step(self, *args, **kwargs):
        return


if __name__ == "__main__":
    main(Probe, "direct.sqlite")
