"""Fütterungszeiten eines Tiereintrags."""


def replace_times(cur, es_id: int, times: list) -> None:
    """
    Gleicht die Uhrzeiten an die gesendete Liste an. Nur entfallene werden
    gelöscht und nur neue angelegt, damit Wochentag und Notiz der übrigen
    erhalten bleiben.
    """
    cur.execute("""
        DELETE FROM zoo.feeding_times
        WHERE enclosure_species_id = %s
          AND NOT (feeding_time = ANY (%s::time[]))
    """, (es_id, list(times)))
    for value in dict.fromkeys(times):
        cur.execute("""
            INSERT INTO zoo.feeding_times (enclosure_species_id, feeding_time)
            SELECT %s, %s::time
            WHERE NOT EXISTS (SELECT 1 FROM zoo.feeding_times
                              WHERE enclosure_species_id = %s AND feeding_time = %s::time)
        """, (es_id, value, es_id, value))
