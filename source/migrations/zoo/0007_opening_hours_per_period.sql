-- Je Wochentag sind mehrere Öffnungszeiten mit verschiedenen Zeiträumen erlaubt (ZG-0083).
DROP INDEX zoo.idx_opening_hours_unique;
DROP INDEX zoo.idx_house_opening_hours_unique;

CREATE UNIQUE INDEX idx_opening_hours_unique ON zoo.opening_hours
    (location_id, day_of_week, COALESCE(valid_from, '-infinity'::date), COALESCE(valid_until, 'infinity'::date));
CREATE UNIQUE INDEX idx_house_opening_hours_unique ON zoo.house_opening_hours
    (house_id, day_of_week, COALESCE(valid_from, '-infinity'::date), COALESCE(valid_until, 'infinity'::date));
