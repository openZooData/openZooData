-- Künstlicher Zoo für die API-Tests. Von Hand geschrieben: alle Namen, Texte
-- und Koordinaten sind erfunden. Feste IDs, damit die Tests darauf zeigen können.
BEGIN;

INSERT INTO zoo.zoos (id, slug, name, description, city, country, is_active,
                      top_left_latitude, top_left_longitude,
                      bottom_right_latitude, bottom_right_longitude)
VALUES (1, 'testzoo', 'Testzoo', 'Erfundener Zoo für automatische Tests', 'Musterstadt', 'Nirgendland',
        TRUE, 10.010, 10.000, 10.000, 10.010);

INSERT INTO zoo.species (id, german_name, latin_name, wikidata_id, id_valid) VALUES
    (1, 'Testlöwe',    'Leo probans',     'Q900000001', TRUE),
    (2, 'Testpinguin', 'Avis probans',    'Q900000002', TRUE),
    (3, 'Testfrosch',  'Rana probans',    'Q900000003', TRUE);

INSERT INTO zoo.species_texts (id, species_id, field, de, en) VALUES
    (1, 1, 'description', 'Ein erfundenes Tier.', 'An invented animal.'),
    (2, 1, 'habitat',     'Nur in Tests.',        'Only in tests.'),
    (3, 2, 'description', 'Schwimmt gern.',       'Likes to swim.');

INSERT INTO zoo.translations (entity_type, entity_id, de, en) VALUES
    ('species', 1, 'Testlöwe', 'Test lion'),
    ('species', 2, 'Testpinguin', 'Test penguin'),
    ('species', 3, 'Testfrosch', 'Test frog');

INSERT INTO zoo.domains (id, zoo_id, name, sort_order) VALUES (1, 1, 'Savanne', 1), (2, 1, 'Polar', 2);
INSERT INTO zoo.houses (id, zoo_id, name, domain_id) VALUES (1, 1, 'Testhaus', 1);
INSERT INTO zoo.enclosures (id, zoo_id, name, domain_id, house_id) VALUES (1, 1, 'Testgehege', 1, 1);
INSERT INTO zoo.enclosure_species (id, zoo_id, species_id, domain_id, enclosure_id, house_id, count_adult) VALUES
    (1, 1, 1, 1, 1, 1, 2),
    (2, 1, 2, 2, NULL, NULL, 8),
    (3, 1, 3, 1, NULL, 1, 1);

INSERT INTO zoo.locations (id, zoo_id, name, domain_id, location_type_id) VALUES
    (1, 1, 'Test-WC', 1, 1),
    (2, 1, 'Test-Imbiss', 2, 2);

INSERT INTO zoo.geo_points (entity_type, entity_id, latitude, longitude) VALUES
    ('enclosure_species', 1, 10.004, 10.004),
    ('enclosure_species', 2, 10.006, 10.006),
    ('location', 1, 10.003, 10.005),
    ('house', 1, 10.004, 10.003);

INSERT INTO zoo.feeding_times (species_id, feeding_time, enclosure_species_id) VALUES (1, '11:00', 1);
INSERT INTO zoo.births (zoo_id, species_id, birth_date, count, enclosure_species_id)
    VALUES (1, 2, DATE '2026-01-15', 1, 2);
INSERT INTO zoo.zoo_opening_hours (zoo_id, day_of_week, open_time, close_time)
    VALUES (1, 0, '09:00', '18:00'), (1, NULL, '10:00', '16:00');

INSERT INTO zoo.media (id, zoo_id, filename, storage_path, mime_type, entity_type, entity_id) VALUES
    (1, NULL, 'testloewe.png', 'species/', 'image/png', 'species', 1),
    (2, 1,    'icon.png', 'zoo/testzoo/zoo/', 'image/png', 'zoo', 1);
UPDATE zoo.species SET icon_media_id = 1 WHERE id = 1;
UPDATE zoo.zoos SET icon_media_id = 2 WHERE id = 1;

-- Zweiter Zoo als Ziel für die Tests zur Trennung zwischen Zoos.
INSERT INTO zoo.zoos (id, slug, name, city, country, is_active)
    VALUES (2, 'nachbarzoo', 'Nachbarzoo', 'Musterstadt', 'Nirgendland', TRUE);
INSERT INTO zoo.domains (id, zoo_id, name, sort_order) VALUES (3, 2, 'Nachbarbereich', 1);
INSERT INTO zoo.houses (id, zoo_id, name, domain_id) VALUES (2, 2, 'Nachbarhaus', 3);
INSERT INTO zoo.enclosures (id, zoo_id, name, domain_id) VALUES (2, 2, 'Nachbargehege', 3);
INSERT INTO zoo.enclosure_species (id, zoo_id, species_id, domain_id, enclosure_id, count_adult)
    VALUES (4, 2, 1, 3, 2, 1);
INSERT INTO zoo.geo_points (entity_type, entity_id, latitude, longitude) VALUES
    ('enclosure', 2, 20.001, 20.001),
    ('house', 2, 20.002, 20.002);

-- Die Zähler hinter die festen IDs setzen.
SELECT setval(pg_get_serial_sequence('zoo.' || t, 'id'), 100)
FROM unnest(ARRAY['zoos', 'species', 'species_texts', 'domains', 'houses', 'enclosures',
                  'enclosure_species', 'locations', 'media']) AS t;

COMMIT;
