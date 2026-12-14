"""Dedicated executable. Never reuse paper accounts or replay its signals."""
from .app import main
from .broker import Direct

if __name__ == "__main__":
    main(Direct, "direct.sqlite")
