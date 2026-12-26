import typing as t
from inspect import iscoroutinefunction

from blinker import Namespace as _BlinkerNamespace
from blinker.base import NamedSignal as _BlinkerNamedSignal

# Blinker >= 1.6 supports async receivers natively through the
# ``_async_wrapper`` argument to ``send``.
_blinker_supports_async = hasattr(_BlinkerNamedSignal, "send_async")


class _FlaskSignal(_BlinkerNamedSignal):
    """A named Blinker signal that supports ``async def`` receivers when
    sending synchronously, by passing an ``_async_wrapper`` that converts
    a coroutine function to a sync callable. Flask passes
    :meth:`Flask.ensure_sync <flask.Flask.ensure_sync>`.

    On Blinker >= 1.6 this defers to Blinker's own implementation.
    """

    def send(  # type: ignore[override]
        self,
        *sender: t.Any,
        _async_wrapper: t.Optional[t.Callable[[t.Callable], t.Callable]] = None,
        **kwargs: t.Any,
    ) -> t.List[t.Tuple[t.Callable, t.Any]]:
        if _blinker_supports_async:
            return super().send(  # type: ignore[call-arg]
                *sender, _async_wrapper=_async_wrapper, **kwargs
            )

        if len(sender) == 0:
            sender_obj = None
        elif len(sender) > 1:
            raise TypeError(
                f"send() accepts only one positional argument, {len(sender)} given"
            )
        else:
            sender_obj = sender[0]

        if getattr(self, "is_muted", False) or not self.receivers:
            return []

        result = []

        for receiver in self.receivers_for(sender_obj):
            func = receiver

            if iscoroutinefunction(receiver):
                if _async_wrapper is None:
                    raise RuntimeError("Cannot send to a coroutine function.")

                func = _async_wrapper(receiver)

            result.append((receiver, func(sender_obj, **kwargs)))

        return result


class Namespace(_BlinkerNamespace):
    """A mapping of signal names to signals. Signals created through
    this namespace support ``async def`` receivers.
    """

    def signal(  # type: ignore[override]
        self, name: str, doc: t.Optional[str] = None
    ) -> _FlaskSignal:
        try:
            return self[name]  # type: ignore[return-value]
        except KeyError:
            return self.setdefault(name, _FlaskSignal(name, doc))  # type: ignore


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
