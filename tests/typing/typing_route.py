"""Static typing checks for response callbacks and views. Checked by mypy
(see the ``[mypy]`` section in ``setup.cfg``), not collected by pytest.
"""
from flask import after_this_request
from flask import Blueprint
from flask import Flask
from flask import Response
from flask.typing import ResponseReturnValue

app = Flask(__name__)
bp = Blueprint("bp", __name__)


class CustomResponse(Response):
    pass


@app.after_request
def after_base(response: Response) -> Response:
    return response


@app.after_request
def after_custom(response: CustomResponse) -> CustomResponse:
    return response


@bp.after_app_request
def bp_after_custom(response: CustomResponse) -> CustomResponse:
    return response


@app.route("/")
def index() -> str:
    @after_this_request
    def after_this(response: CustomResponse) -> CustomResponse:
        return response

    return "index"


@app.route("/typed/<int:value>")
def typed(value: int) -> ResponseReturnValue:
    return {"value": value}


# The route decorator preserves the original signature.
typed_result: ResponseReturnValue = typed(1)


def plain_view() -> str:
    return ""


app.add_url_rule("/plain", view_func=plain_view)
bp.add_url_rule("/plain", view_func=plain_view)
