import typing as t

from blinker import NamedSignal
from blinker import Namespace


class _FlaskSignal(NamedSignal):
    """A :class:`blinker.NamedSignal` whose :meth:`send` accepts an
    ``_async_wrapper`` used to call receivers. Flask passes
    :meth:`Flask.ensure_sync` so that async receivers are supported.
    """

    def send(  # type: ignore[override]
        self,
        *sender: t.Any,
        _async_wrapper: t.Optional[t.Callable[[t.Callable], t.Callable]] = None,
        **kwargs: t.Any,
    ) -> t.List[t.Tuple[t.Callable, t.Any]]:
        if _async_wrapper is None:
            return super().send(*sender, **kwargs)

        if len(sender) > 1:
            raise TypeError(
                "send() accepts only one positional argument,"
                f" {len(sender)} given"
            )

        sender_obj = sender[0] if sender else None

        if not self.receivers:
            return []

        return [
            (receiver, _async_wrapper(receiver)(sender_obj, **kwargs))
            for receiver in self.receivers_for(sender_obj)
        ]


class _FlaskNamespace(Namespace):
    def signal(self, name: str, doc: t.Optional[str] = None) -> _FlaskSignal:
        try:
            return self[name]  # type: ignore[return-value]
        except KeyError:
            return self.setdefault(name, _FlaskSignal(name, doc))  # type: ignore


# This namespace is only for signals provided by Flask itself.
_signals = _FlaskNamespace()

template_rendered = _signals.signal("template-rendered")
before_render_template = _signals.signal("before-render-template")
request_started = _signals.signal("request-started")
request_finished = _signals.signal("request-finished")
request_tearing_down = _signals.signal("request-tearing-down")
got_request_exception = _signals.signal("got-request-exception")
appcontext_tearing_down = _signals.signal("appcontext-tearing-down")
appcontext_pushed = _signals.signal("appcontext-pushed")
appcontext_popped = _signals.signal("appcontext-popped")
message_flashed = _signals.signal("message-flashed")


def __getattr__(name: str) -> t.Any:
    if name == "signals_available":
        import warnings

        warnings.warn(
            "The 'signals_available' attribute is deprecated and will be removed in"
            " Flask 2.4. Signals are always available.",
            DeprecationWarning,
            stacklevel=2,
        )
        return True

    raise AttributeError(name)
