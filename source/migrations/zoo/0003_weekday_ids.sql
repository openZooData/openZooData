-- Wochentage der Öffnungszeiten als Nummer: 0 = Montag bis 6 = Sonntag,
-- NULL = täglich. Ein unbekannter Wert wird zu -1 und verletzt die Prüfregel,
-- damit die Migration scheitert statt still "täglich" daraus zu machen.

CREATE FUNCTION pg_temp.weekday_number(value text) RETURNS smallint
LANGUAGE sql IMMUTABLE AS $$
    SELECT (CASE
        WHEN value IS NULL OR btrim(value) = '' THEN NULL
        WHEN lower(btrim(value)) IN ('monday', 'montag', '0') THEN 0
        WHEN lower(btrim(value)) IN ('tuesday', 'dienstag', '1') THEN 1
        WHEN lower(btrim(value)) IN ('wednesday', 'mittwoch', '2') THEN 2
        WHEN lower(btrim(value)) IN ('thursday', 'donnerstag', '3') THEN 3
        WHEN lower(btrim(value)) IN ('friday', 'freitag', '4') THEN 4
        WHEN lower(btrim(value)) IN ('saturday', 'samstag', '5') THEN 5
        WHEN lower(btrim(value)) IN ('sunday', 'sonntag', '6') THEN 6
        ELSE -1
    END)::smallint
$$;

ALTER TABLE zoo.zoo_opening_hours
    ALTER COLUMN day_of_week TYPE smallint USING pg_temp.weekday_number(day_of_week),
    ADD CONSTRAINT zoo_opening_hours_day_check CHECK (day_of_week BETWEEN 0 AND 6);
ALTER TABLE zoo.house_opening_hours
    ALTER COLUMN day_of_week TYPE smallint USING pg_temp.weekday_number(day_of_week),
    ADD CONSTRAINT house_opening_hours_day_check CHECK (day_of_week BETWEEN 0 AND 6);
ALTER TABLE zoo.opening_hours
    ALTER COLUMN day_of_week TYPE smallint USING pg_temp.weekday_number(day_of_week),
    ADD CONSTRAINT opening_hours_day_check CHECK (day_of_week BETWEEN 0 AND 6);
