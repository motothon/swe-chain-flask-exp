import typing as t
from contextvars import ContextVar

from werkzeug.local import LocalProxy

if t.TYPE_CHECKING:  # pragma: no cover
    from .app import Flask
    from .ctx import _AppCtxGlobals
    from .ctx import AppContext
    from .ctx import RequestContext
    from .sessions import SessionMixin
    from .wrappers import Request


class _FakeStack:
    """Compatibility shim for the removed ``LocalStack`` objects. Reads
    and writes go to the context var that now stores the context.
    Every access shows a deprecation warning.
    """

    def __init__(self, name: str, cv: ContextVar) -> None:
        self.name = name
        self.cv = cv

    def _warn(self) -> None:
        import warnings

        warnings.warn(
            f"'_{self.name}_ctx_stack' is deprecated and will be"
            " removed in Flask 2.3. Use 'g' to store data, or"
            f" '{self.name}_ctx' to access the current context.",
            DeprecationWarning,
            stacklevel=3,
        )

    def push(self, obj: t.Any) -> None:
        self._warn()
        self.cv.set(obj)

    def pop(self) -> t.Any:
        self._warn()
        ctx = self.cv.get(None)
        self.cv.set(None)
        return ctx

    @property
    def top(self) -> t.Optional[t.Any]:
        self._warn()
        return self.cv.get(None)


_no_app_msg = """\
Working outside of application context.

This typically means that you attempted to use functionality that needed
the current application. To solve this, set up an application context
with app.app_context(). See the documentation for more information.\
"""
_no_req_msg = """\
Working outside of request context.

This typically means that you attempted to use functionality that needed
an active HTTP request. Consult the documentation on testing for
information about how to avoid this problem.\
"""

# Kept for compatibility with code that imported the old names.
_app_ctx_err_msg = _no_app_msg
_request_ctx_err_msg = _no_req_msg

_cv_app: "ContextVar[AppContext]" = ContextVar("flask.app_ctx")
_cv_request: "ContextVar[RequestContext]" = ContextVar("flask.request_ctx")

__app_ctx_stack = _FakeStack("app", _cv_app)
__request_ctx_stack = _FakeStack("request", _cv_request)


def _make_proxy(cv: ContextVar, name: t.Optional[str], message: str) -> t.Any:
    def _lookup() -> t.Any:
        obj = cv.get(None)

        if obj is None:
            raise RuntimeError(message)

        if name is None:
            return obj

        return getattr(obj, name)

    return LocalProxy(_lookup)


# context locals
app_ctx: "AppContext" = _make_proxy(_cv_app, None, _no_app_msg)
current_app: "Flask" = _make_proxy(_cv_app, "app", _no_app_msg)
g: "_AppCtxGlobals" = _make_proxy(_cv_app, "g", _no_app_msg)

request_ctx: "RequestContext" = _make_proxy(_cv_request, None, _no_req_msg)
request: "Request" = _make_proxy(_cv_request, "request", _no_req_msg)
session: "SessionMixin" = _make_proxy(_cv_request, "session", _no_req_msg)


def __getattr__(name: str) -> t.Any:
    if name == "_app_ctx_stack":
        import warnings

        warnings.warn(
            "'_app_ctx_stack' is deprecated and will be removed in Flask 2.3.",
            DeprecationWarning,
            stacklevel=2,
        )
        return __app_ctx_stack

    if name == "_request_ctx_stack":
        import warnings

        warnings.warn(
            "'_request_ctx_stack' is deprecated and will be removed in Flask 2.3.",
            DeprecationWarning,
            stacklevel=2,
        )
        return __request_ctx_stack

    raise AttributeError(name)
