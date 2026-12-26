"""Why something could not be saved, as a sentence for the person who asked."""


class TransportError(Exception):
    """Nothing was written. The message says why, in words somebody can act on."""


class NotAllowed(TransportError):
    """This login may read and not change."""


class TheTotalMoved(TransportError):
    """What the family owes is not what the form showed. The form shows the new figures."""


__all__ = ["NotAllowed", "TheTotalMoved", "TransportError"]
