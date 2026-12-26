"""Static typing checks for Flask context managers. Checked by mypy
(see the ``[mypy]`` section in ``setup.cfg``), not collected by pytest.
"""
from contextlib import ExitStack

from flask import Flask

app = Flask(__name__)

# Context managers are compatible with ExitStack, which calls
# ``__exit__(None, None, None)`` on a clean exit.
with ExitStack() as stack:
    stack.enter_context(app.app_context())
    stack.enter_context(app.test_request_context())
    stack.enter_context(app.test_client())

ctx = app.app_context()
ctx.__enter__()
ctx.__exit__(None, None, None)

client = app.test_client()
client.__enter__()
client.__exit__(None, None, None)
