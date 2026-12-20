"""Classificacao de janela tarifaria Maritaca/DeepSeek a partir de timestamp UTC."""

from datetime import datetime, timedelta, timezone

_BRT = timezone(timedelta(hours=-3))
_UTC = timezone.utc


def classify_tariff_window(iso_utc: str) -> dict:
    """Classifica a janela tarifaria de um timestamp ISO-8601 com timezone.

    Retorna {"maritaca": "peak"|"off-peak", "deepseek": "peak"|"off-peak"}.
    Lanca ValueError para strings invalidas ou sem timezone explicita.
    """
    dt_utc = _parse_iso_utc(iso_utc)

    brt_hour = dt_utc.astimezone(_BRT).hour
    maritaca = "off-peak" if brt_hour >= 22 or brt_hour < 6 else "peak"

    utc_hour = dt_utc.hour
    is_weekday = dt_utc.weekday() in (0, 1, 2, 3, 4)
    in_deepseek_peak = (1 <= utc_hour < 4) or (6 <= utc_hour < 10)
    deepseek = "peak" if (is_weekday and in_deepseek_peak) else "off-peak"

    return {"maritaca": maritaca, "deepseek": deepseek}


def _parse_iso_utc(iso_utc: str) -> datetime:
    if not isinstance(iso_utc, str):
        raise ValueError("timestamp deve ser uma string ISO-8601")

    value = iso_utc.strip()
    if not value:
        raise ValueError("timestamp vazio")

    # Normaliza o sufixo 'Z' para '+00:00' (portavel entre versoes do Python).
    if value[-1] in ("Z", "z"):
        value = value[:-1] + "+00:00"

    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"timestamp invalido: {iso_utc!r}") from exc

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"timestamp sem timezone: {iso_utc!r}")

    return parsed.astimezone(_UTC)
