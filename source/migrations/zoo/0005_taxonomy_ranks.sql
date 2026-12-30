-- Familien waren als Klasse gespeichert (falsche Wikidata-QID im Code). Welche
-- Stufe ein Eintrag hat, steht in der Spalte, über die die Arten ihn verwenden.
UPDATE zoo.taxonomy t
SET rank = used.rank
FROM (
    SELECT v.qid, min(v.rank) AS rank
    FROM zoo.species s
    CROSS JOIN LATERAL (VALUES
        ('kingdom', s.tax_kingdom_id), ('phylum', s.tax_phylum_id),
        ('class',   s.tax_class_id),   ('order',  s.tax_order_id),
        ('family',  s.tax_family_id),  ('genus',  s.tax_genus_id)
    ) AS v(rank, qid)
    WHERE v.qid <> ''
    GROUP BY v.qid
    HAVING count(DISTINCT v.rank) = 1
) AS used
WHERE t.wikidata_id = used.qid AND t.rank IS DISTINCT FROM used.rank;
