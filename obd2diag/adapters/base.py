"""Interface every adapter implements.

The rest of the app only talks to this, so another adapter (such as a
Delphi/Autocom VCI) can be added without touching the OBD2 code or the UI.
"""

from abc import ABC, abstractmethod


class AdapterError(Exception):
    """The adapter or the vehicle could not complete a request."""


class NoData(AdapterError):
    """No ECU answered the request."""


class Adapter(ABC):
    #: True when the vehicle bus is CAN (changes the trouble code layout).
    is_can = True

    @abstractmethod
    def connect(self):
        """Open the link and initialise the vehicle bus."""

    @abstractmethod
    def close(self):
        """Release the link."""

    @abstractmethod
    def request(self, data: bytes):
        """Send an OBD2 request.

        Returns {ecu_id: [message, ...]}, where each message is the response
        payload starting at the response mode byte (e.g. 41 0C 1A F8).
        """

    def start_module_access(self):
        """Prepare for requests to single modules (beyond standard OBD2)."""
        raise AdapterError("This adapter cannot reach individual modules")

    def module_request(self, address: int, data: bytes):
        """Send a diagnostic request to one module and return its messages."""
        raise AdapterError("This adapter cannot reach individual modules")

    def end_module_access(self):
        """Go back to standard OBD2."""

    def info(self):
        """Human readable details about the adapter and the link."""
        return {}
