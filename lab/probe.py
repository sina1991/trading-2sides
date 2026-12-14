"""Connection-only commissioning of Direct. The worker only receives 'probe'."""
from .app import main
from .broker import Direct, call


def observe(i, role, credentials, op, params):
    if op != "snapshot" or params:
        raise ValueError("connection test only")
    return call(i, role, credentials, "probe", {})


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
