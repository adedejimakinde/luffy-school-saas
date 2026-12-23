"""Kobo as a person reads it, and as a spreadsheet adds it. Integers throughout, never a float."""


def naira(kobo: int) -> str:
    """`₦1,500.50`, and `-₦1,500.50` below zero."""
    whole, part = divmod(abs(int(kobo)), 100)
    return f"{'-' if kobo < 0 else ''}₦{whole:,}.{part:02d}"


def plain(kobo: int) -> str:
    """`1500.50`: naira with two decimals, no sign for the currency and no commas."""
    whole, part = divmod(abs(int(kobo)), 100)
    return f"{'-' if kobo < 0 else ''}{whole}.{part:02d}"


__all__ = ["naira", "plain"]
