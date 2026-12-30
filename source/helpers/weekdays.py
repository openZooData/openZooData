"""
Wochentage: gespeichert als 0 = Montag bis 6 = Sonntag, None = täglich.
Dieselbe Zählung wie bei den Fütterungszeiten.
"""

NAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
# Die installierte ZooMap erwartet in der veröffentlichten Datei deutsche Namen.
GERMAN_NAMES = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")


def parse(value) -> int | None:
    """Nummer 0–6 oder englischer Name; None bleibt None. Sonst ValueError."""
    if value is None:
        return None
    if isinstance(value, str) and value in NAMES:
        return NAMES.index(value)
    if type(value) is int and 0 <= value <= 6:
        return value
    raise ValueError(value)


def with_names(row) -> dict:
    """Datenbankzeile für die API: day_of_week als Name, day_of_week_id als Nummer."""
    result = dict(row)
    day = result.get("day_of_week")
    result["day_of_week"] = None if day is None else NAMES[day]
    result["day_of_week_id"] = day
    return result


def expand_for_export(rows: list[tuple]) -> list[tuple]:
    """
    Zeilen (id, ort, tag, von, bis, gültig_ab, gültig_bis, label) für die
    veröffentlichte Datei: deutscher Name, Nummer als letzte Spalte.

    Ein täglicher Eintrag gilt für jeden Tag, für den es beim selben Ort und
    Gültigkeitszeitraum keinen eigenen gibt. Die IDs werden neu vergeben.
    """
    own_days = {(row[1], row[5], row[6], row[2]) for row in rows if row[2] is not None}
    result = []
    for row in sorted(rows, key=lambda r: (r[1], r[0])):
        _, place, day, *rest = row
        if day is None:
            days = [d for d in range(7) if (place, row[5], row[6], d) not in own_days]
        else:
            days = [day]
        for number in days:
            result.append((len(result) + 1, place, GERMAN_NAMES[number], *rest, number))
    return result
