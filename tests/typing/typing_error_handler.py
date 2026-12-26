"""Static typing checks for error handlers. Checked by mypy (see the
``[mypy]`` section in ``setup.cfg``), not collected by pytest.
"""
import typing as t

from werkzeug.exceptions import BadRequest

from flask import Flask
from flask.typing import ResponseReturnValue

app = Flask(__name__)


@app.errorhandler(400)
def handle_400(e: Exception) -> ResponseReturnValue:
    return "bad request", 400


@app.errorhandler(BadRequest)
def handle_bad_request(e: BadRequest) -> str:
    return ""


@app.errorhandler(ValueError)
def handle_value_error(e: ValueError) -> ResponseReturnValue:
    return {"error": str(e)}, 500


@app.errorhandler(KeyError)
def handle_accept_base(e: Exception) -> str:
    return ""


def handle_registered(e: LookupError) -> str:
    return ""


app.register_error_handler(LookupError, handle_registered)


class CustomError(Exception):
    pass


@app.errorhandler(CustomError)
def handle_custom(e: CustomError) -> str:
    return ""


# The same handler can be registered for multiple exceptions, using a
# union type for the argument.
@app.errorhandler(KeyError)
@app.errorhandler(ValueError)
def handle_multiple(e: t.Union[KeyError, ValueError]) -> str:
    return ""


@app.errorhandler(LookupError)
@app.errorhandler(TypeError)
def handle_multiple_base(e: Exception) -> ResponseReturnValue:
    return "", 500
