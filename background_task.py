# pyright: standard

""" Runs slow work (the optimization, the solver comparison) on a background thread, so the window stays responsive,
and hands the result back on the main thread, where the scene and the panel can be changed safely. The compiled
calculations release Python's GIL (``nogil=True``), so they really do run alongside the window. """

import threading
from typing import Any, Callable


class BackgroundTask:
    """ One piece of work at a time on a background thread. Call ``poll`` every frame: once the work is done, it
    calls ``on_success`` with its result, or ``on_failure`` with the exception it raised. """

    def __init__(self, on_success: Callable[[Any], None], on_failure: Callable[[Exception], None]) -> None:
        self.on_success, self.on_failure = on_success, on_failure
        self._thread: threading.Thread | None = None
        self._outcome: tuple[bool, Any] = (False, None)  # (whether it succeeded, the result or the exception)

    @property
    def running(self) -> bool:
        return self._thread is not None

    def start(self, work: Callable[..., Any], *args) -> None:
        """ Calls ``work(*args)`` on a background thread, unless the last work hasn't finished yet. """
        if self.running:
            return

        def run():
            try:
                self._outcome = (True, work(*args))
            except Exception as error:  # Handed to ``on_failure`` rather than lost on the background thread.
                self._outcome = (False, error)

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    def poll(self) -> None:
        """ Hands the outcome over if the work has just finished. """
        if self._thread is None or self._thread.is_alive():
            return
        self._thread = None
        succeeded, result = self._outcome
        (self.on_success if succeeded else self.on_failure)(result)
