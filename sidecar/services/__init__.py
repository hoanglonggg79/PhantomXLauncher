from .bus import get_event_bus, EventBus, ProgressEvent, LogEvent, CompleteEvent

__all__ = ["get_event_bus", "EventBus", "ProgressEvent", "LogEvent", "CompleteEvent"]


def __getattr__(name: str):
    if name == "supporter":
        from importlib import import_module

        module = import_module(f"{__name__}.supporter")
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
