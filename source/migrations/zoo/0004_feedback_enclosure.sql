-- Die installierte ZooMap meldet das Gehege, nicht den Tiereintrag.
ALTER TABLE zoo.feedback
    ADD COLUMN enclosure_id integer REFERENCES zoo.enclosures(id) ON DELETE SET NULL;
