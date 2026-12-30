"""Position eines Eintrags entfernen."""


def clears_position(data: dict) -> bool:
    """
    Nur ausdrückliches null für beide Werte leert die Position. Fehlende Felder
    lassen sie unverändert.
    """
    return all(key in data and data[key] is None for key in ("latitude", "longitude"))


def delete_position(cur, entity_type: str, entity_id: int) -> None:
    cur.execute("DELETE FROM zoo.geo_points WHERE entity_type = %s AND entity_id = %s",
                (entity_type, entity_id))
