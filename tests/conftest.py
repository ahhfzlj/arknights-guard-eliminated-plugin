import os

# Headless / sandboxed test defaults so SDL audio and Qt GUI tests run deterministically
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
