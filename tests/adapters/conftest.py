import importlib.util
import threading
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tinyshop = _load("tinyshop", FIXTURES / "tinyshop.py")


class Running:
    def __init__(self, server):
        self.server = server
        self.shop = server.shop
        self.url = f"http://127.0.0.1:{server.server_address[1]}"
        threading.Thread(target=server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def served():
    """Start a tinyshop on a free port; `served(tokens=...)` makes more than one."""
    running = []

    def start(tokens=None):
        r = Running(tinyshop.make_server(tokens))
        running.append(r)
        return r

    yield start
    for r in running:
        r.close()
