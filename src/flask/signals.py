import inspect
import typing as t

from blinker import Namespace as _BlinkerNamespace
from blinker import NamedSignal as _BlinkerNamedSignal

# Blinker >= 1.6 supports ``_async_wrapper`` natively in ``send``.
_native_async_wrapper = (
    "_async_wrapper" in inspect.signature(_BlinkerNamedSignal.send).parameters
)


class _FlaskNamedSignal(_BlinkerNamedSignal):  # type: ignore[misc]
    """A blinker signal whose ``send`` accepts an ``_async_wrapper``
    callable used to call ``async def`` receivers, even on Blinker
    versions that do not support it natively.
    """

    def send(  # type: ignore[override]
        self,
        *sender: t.Any,
        _async_wrapper: t.Optional[t.Callable[[t.Callable], t.Callable]] = None,
        **kwargs: t.Any,
    ) -> t.List[t.Tuple[t.Callable, t.Any]]:
        if _native_async_wrapper:
            return super().send(*sender, _async_wrapper=_async_wrapper, **kwargs)

        if len(sender) > 1:
            raise TypeError(
                "send() accepts only one positional argument,"
                f" {len(sender)} given"
            )

        sender_obj = sender[0] if sender else None

        if getattr(self, "is_muted", False) or not self.receivers:
            return []

        rv = []

        for receiver in self.receivers_for(sender_obj):
            if inspect.iscoroutinefunction(receiver):
                if _async_wrapper is None:
                    raise RuntimeError("Cannot send to a coroutine function.")

                receiver = _async_wrapper(receiver)

            rv.append((receiver, receiver(sender_obj, **kwargs)))

        return rv


class Namespace(_BlinkerNamespace):  # type: ignore[misc]
    def signal(self, name: str, doc: t.Optional[str] = None) -> _FlaskNamedSignal:
        try:
            return self[name]  # type: ignore[no-any-return]
        except KeyError:
            return self.setdefault(  # type: ignore[no-any-return]
                name, _FlaskNamedSignal(name, doc)
            )


# This namespace is only for signals provided by Flask itself.
_signals = Namespace()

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
