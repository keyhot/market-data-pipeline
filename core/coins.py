"""The plain names of the coins this project follows. No imports: whoever says a coin's
name must not load pandas, the database driver and the world package for two words."""

COIN_NAMES = {"BTCUSDT": "Bitcoin", "ETHUSDT": "Ethereum"}


def coin_name(symbol) -> str | None:
    """The plain name of a coin we know ("BTCUSDT" -> "Bitcoin"), else None: the
    spoken lines say an unknown symbol as it is."""
    return COIN_NAMES.get(symbol) if isinstance(symbol, str) else None
