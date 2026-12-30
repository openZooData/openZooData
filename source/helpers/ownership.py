"""
Verweise auf Bereiche, Häuser und Gehege müssen zum selben Zoo gehören.
Arten und Medien sind dagegen für alle Zoos gemeinsam und werden hier nicht
geprüft.
"""

_TABLES = {
    "domain_id":    "zoo.domains",
    "house_id":     "zoo.houses",
    "enclosure_id": "zoo.enclosures",
}


def foreign_reference(cur, zoo_slug: str, data: dict) -> str | None:
    """
    Name des ersten Verweisfelds in data, das nicht auf einen Datensatz dieses
    Zoos zeigt, sonst None. Fehlende und leere (None) Felder sind zulässig.
    """
    for field, table in _TABLES.items():
        value = data.get(field)
        if value is None:
            continue
        try:
            value = int(value)
        except (TypeError, ValueError):
            return field
        cur.execute(f"""
            SELECT 1 FROM {table}
            WHERE id = %s AND zoo_id = (SELECT id FROM zoo.zoos WHERE slug = %s)
        """, (value, zoo_slug))
        if not cur.fetchone():
            return field
    return None
