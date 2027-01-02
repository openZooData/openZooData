-- Derselbe Tag und Zeitraum nur einmal, auch „täglich“ (NULL) und beim Zoo (ZG-0087, ZG-0088).
-- Vorhandene Doppelte werden nicht gelöscht: Die Migration nennt sie und bricht ab.
DO $$
DECLARE
    doubled text;
BEGIN
    SELECT string_agg(format('%s (%s)', place, COALESCE(
               (ARRAY['Montag','Dienstag','Mittwoch','Donnerstag','Freitag','Samstag','Sonntag'])[day_of_week + 1],
               'Täglich')), '; ')
      INTO doubled
      FROM (
        SELECT 'Zoo ' || z.slug AS place, h.day_of_week
          FROM zoo.zoo_opening_hours h JOIN zoo.zoos z ON z.id = h.zoo_id
         GROUP BY z.slug, h.day_of_week, h.valid_from, h.valid_until HAVING count(*) > 1
        UNION ALL
        SELECT 'Zoo ' || z.slug || ', Location ' || l.name, h.day_of_week
          FROM zoo.opening_hours h JOIN zoo.locations l ON l.id = h.location_id
          JOIN zoo.zoos z ON z.id = l.zoo_id
         GROUP BY z.slug, l.id, l.name, h.day_of_week, h.valid_from, h.valid_until HAVING count(*) > 1
        UNION ALL
        SELECT 'Zoo ' || z.slug || ', Haus ' || o.name, h.day_of_week
          FROM zoo.house_opening_hours h JOIN zoo.houses o ON o.id = h.house_id
          JOIN zoo.zoos z ON z.id = o.zoo_id
         GROUP BY z.slug, o.id, o.name, h.day_of_week, h.valid_from, h.valid_until HAVING count(*) > 1
      ) AS duplicates;
    IF doubled IS NOT NULL THEN
        RAISE EXCEPTION 'Doppelte Öffnungszeiten bitte zuerst löschen: %', doubled;
    END IF;
END $$;

DROP INDEX zoo.idx_opening_hours_unique;
DROP INDEX zoo.idx_house_opening_hours_unique;

CREATE UNIQUE INDEX idx_opening_hours_unique ON zoo.opening_hours
    (location_id, day_of_week, valid_from, valid_until) NULLS NOT DISTINCT;
CREATE UNIQUE INDEX idx_house_opening_hours_unique ON zoo.house_opening_hours
    (house_id, day_of_week, valid_from, valid_until) NULLS NOT DISTINCT;
CREATE UNIQUE INDEX idx_zoo_opening_hours_unique ON zoo.zoo_opening_hours
    (zoo_id, day_of_week, valid_from, valid_until) NULLS NOT DISTINCT;
