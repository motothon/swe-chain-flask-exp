"""Runtime checks of the public callback typing contracts. These pin
the shape of the aliases in ``flask.typing`` since a static type
checker is not part of the test run.
"""
import os
import typing as t

import flask
from flask import typing as ft


def _return_type(alias):
    return alias.__args__[-1]


def test_error_handler_callable_is_generic_over_exception():
    assert len(ft.ErrorHandlerCallable.__parameters__) == 1
    specific = ft.ErrorHandlerCallable[KeyError]
    assert specific.__args__[0] is KeyError
    assert _return_type(specific) == ft.ResponseReturnValue


def test_response_return_value_is_not_generic():
    # Subscripting ErrorHandlerCallable must only bind the exception.
    assert getattr(ft.ResponseReturnValue, "__parameters__", ()) == ()


def test_teardown_callable_returns_none():
    assert _return_type(ft.TeardownCallable) is type(None)


def test_before_request_may_return_response():
    assert _return_type(ft.BeforeRequestCallable) == t.Optional[
        ft.ResponseReturnValue
    ]
    assert _return_type(ft.BeforeFirstRequestCallable) is type(None)


def test_template_callables_accept_any_arguments():
    for alias in (
        ft.TemplateFilterCallable,
        ft.TemplateGlobalCallable,
        ft.TemplateTestCallable,
    ):
        assert alias.__args__[0] is Ellipsis


def test_static_folder_accepts_pathlike():
    for cls in (flask.Flask, flask.Blueprint):
        hint = cls.__init__.__annotations__["static_folder"]
        assert os.PathLike in hint.__args__
        assert str in hint.__args__
        assert type(None) in hint.__args__


def test_errorhandler_is_generic_over_registered_exception():
    from flask.scaffold import Scaffold

    hints = Scaffold.register_error_handler.__annotations__
    assert "GenericException" in str(hints["f"])
    assert "GenericException" in str(hints["code_or_exception"])
    assert "GenericException" in str(Scaffold.errorhandler.__annotations__["return"])


def test_specific_error_handler_runs_unchanged():
    app = flask.Flask(__name__)

    def handle_key_error(e: KeyError) -> ft.ResponseReturnValue:
        return f"key {e.args[0]}", 400

    app.register_error_handler(KeyError, handle_key_error)

    @app.route("/")
    def index():
        raise KeyError("x")

    rv = app.test_client().get("/")
    assert rv.status_code == 400
    assert rv.data == b"key x"
