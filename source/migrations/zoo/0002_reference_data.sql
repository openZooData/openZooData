-- Stammdaten der Zoo-Datenbank.

INSERT INTO zoo.feedback_report_reasons (id, slug, label_de) VALUES (1, 'factually_incorrect', 'Sachlich falsch');
INSERT INTO zoo.feedback_report_reasons (id, slug, label_de) VALUES (2, 'outdated', 'Veraltet');
INSERT INTO zoo.feedback_report_reasons (id, slug, label_de) VALUES (3, 'wrong_species', 'Falsche Tierart');
INSERT INTO zoo.feedback_report_reasons (id, slug, label_de) VALUES (4, 'inappropriate', 'Unangemessener Inhalt');

INSERT INTO zoo.feedback_types (id, slug, label_de, entity_type, requires_admin_review, is_active) VALUES (1, 'feeding_time', 'Fütterungszeit korrigieren', 'enclosure', true, true);
INSERT INTO zoo.feedback_types (id, slug, label_de, entity_type, requires_admin_review, is_active) VALUES (2, 'position', 'GPS-Position korrigieren', 'enclosure', true, true);
INSERT INTO zoo.feedback_types (id, slug, label_de, entity_type, requires_admin_review, is_active) VALUES (3, 'new_species_wikidata', 'Neue Tierart (Wikidata)', 'enclosure', true, true);
INSERT INTO zoo.feedback_types (id, slug, label_de, entity_type, requires_admin_review, is_active) VALUES (4, 'new_species_existing', 'Bekannte Tierart ergänzen', 'enclosure', true, true);
INSERT INTO zoo.feedback_types (id, slug, label_de, entity_type, requires_admin_review, is_active) VALUES (5, 'species_birthday', 'Nachwuchs / Geburt', 'enclosure', true, true);
INSERT INTO zoo.feedback_types (id, slug, label_de, entity_type, requires_admin_review, is_active) VALUES (6, 'count_adult', 'Anzahl adulte Tiere', 'enclosure', true, true);
INSERT INTO zoo.feedback_types (id, slug, label_de, entity_type, requires_admin_review, is_active) VALUES (7, 'count_juvenile', 'Anzahl juvenile Tiere', 'enclosure', true, true);
INSERT INTO zoo.feedback_types (id, slug, label_de, entity_type, requires_admin_review, is_active) VALUES (8, 'text_incorrect', 'Text fehlerhaft melden', 'text', true, true);
INSERT INTO zoo.feedback_types (id, slug, label_de, entity_type, requires_admin_review, is_active) VALUES (9, 'text_helpful', 'Text hilfreich', 'text', false, true);
INSERT INTO zoo.feedback_types (id, slug, label_de, entity_type, requires_admin_review, is_active) VALUES (10, 'text_excellent', 'Text besonders gut', 'text', false, true);

INSERT INTO zoo.iucn_status (id, wikidata_id, code, name) VALUES (1, 'Q211005', 'LC', 'Least Concern');
INSERT INTO zoo.iucn_status (id, wikidata_id, code, name) VALUES (2, 'Q96377276', 'LC', 'Least Concern');
INSERT INTO zoo.iucn_status (id, wikidata_id, code, name) VALUES (3, 'Q278113', 'NT', 'Near Threatened');
INSERT INTO zoo.iucn_status (id, wikidata_id, code, name) VALUES (4, 'Q719675', 'VU', 'Vulnerable');
INSERT INTO zoo.iucn_status (id, wikidata_id, code, name) VALUES (5, 'Q11394', 'EN', 'Endangered');
INSERT INTO zoo.iucn_status (id, wikidata_id, code, name) VALUES (6, 'Q219127', 'CR', 'Critically Endangered');
INSERT INTO zoo.iucn_status (id, wikidata_id, code, name) VALUES (7, 'Q237350', 'EW', 'Extinct in the Wild');
INSERT INTO zoo.iucn_status (id, wikidata_id, code, name) VALUES (8, 'Q37517', 'EX', 'Extinct');
INSERT INTO zoo.iucn_status (id, wikidata_id, code, name) VALUES (9, 'Q2765491', 'DD', 'Data Deficient');
INSERT INTO zoo.iucn_status (id, wikidata_id, code, name) VALUES (10, 'Q3245245', 'NE', 'Not Evaluated');

INSERT INTO zoo.iucn_trend (id, wikidata_id, name) VALUES (1, 'Q2494557', 'Increasing');
INSERT INTO zoo.iucn_trend (id, wikidata_id, name) VALUES (2, 'Q2494558', 'Stable');
INSERT INTO zoo.iucn_trend (id, wikidata_id, name) VALUES (3, 'Q2494559', 'Decreasing');
INSERT INTO zoo.iucn_trend (id, wikidata_id, name) VALUES (4, 'Q56364716', 'Unknown');

INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (11, 'sonstiges', 'Sonstiges', 'dots', 99, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (13, 'attraktion', 'Attraktion', 'star', 12, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (14, 'service', 'Service', 'tool', 13, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (16, 'aussichtsplattform', 'Aussichtsplattform', 'Aussichtsplattform', 15, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (1, 'wc', 'WC', 'WC', 1, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (2, 'wickelraum', 'Wickelraum', 'Wickelraum', 2, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (8, 'eingang', 'Eingang', 'Eingang', 8, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (17, 'bluehwiese', 'Blühwiese', 'Bluehwiese', 0, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (18, 'streichelzoo', 'Streichelzoo', 'Streichelzoo', 0, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (4, 'restaurant', 'Restaurant', 'Restaurant', 4, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (9, 'ausgang', 'Ausgang', 'Ausgang', 9, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (5, 'kiosk', 'Kiosk', 'Kiosk', 5, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (10, 'backstube', 'Backstube', 'Bakery', 10, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (20, 'info', 'Info', 'Info', 0, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (6, 'eis', 'Eis', 'Eis', 6, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (3, 'spielplatz', 'Spielplatz', 'Spielplatz', 3, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (12, 'museum', 'Museum', 'Museum', 11, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (19, 'photo', 'Photo', 'Museum', 0, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (7, 'shop', 'Shop', 'Shop', 7, NULL);
INSERT INTO zoo.location_types (id, slug, name, icon, sort_order, icon_media_id) VALUES (15, 'behindertentoilette', 'Behindertentoilette', 'Behinderten WC', 3, NULL);

SELECT pg_catalog.setval('zoo.iucn_status_id_seq', 10, true);

SELECT pg_catalog.setval('zoo.iucn_trend_id_seq', 4, true);

SELECT pg_catalog.setval('zoo.location_types_id_seq', 80, true);

INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('iucn_status', '1', 'Nicht gefährdet', 'Least Concern', 'Preocupación menor', 'Préoccupation mineure', 'Minima preoccupazione', 'Niet bedreigd', 'Najmniejszej troski', 'Pouco preocupante', 'Вызывающий наименьшие опасения', 'En az endişe verici', 'Найменша стурбованість', '无危', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('iucn_status', '2', 'Nicht gefährdet', 'Least Concern', 'Preocupación menor', 'Préoccupation mineure', 'Minima preoccupazione', 'Niet bedreigd', 'Najmniejszej troski', 'Pouco preocupante', 'Вызывающий наименьшие опасения', 'En az endişe verici', 'Найменша стурбованість', '无危', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('iucn_status', '3', 'Potenziell gefährdet', 'Near Threatened', 'Casi amenazado', 'Quasi menacé', 'Quasi minacciato', 'Bijna bedreigd', 'Bliski zagrożenia', 'Quase ameaçado', 'Близкий к уязвимому положению', 'Neredeyse tehdit altında', 'Майже загрожений', '近危', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('iucn_status', '4', 'Gefährdet', 'Vulnerable', 'Vulnerable', 'Vulnérable', 'Vulnerabile', 'Kwetsbaar', 'Narażony', 'Vulnerável', 'Уязвимый', 'Savunmasız', 'Вразливий', '易危', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('iucn_status', '5', 'Stark gefährdet', 'Endangered', 'En peligro', 'En danger', 'In pericolo', 'Bedreigd', 'Zagrożony', 'Em perigo', 'Вымирающий', 'Tehlike altında', 'Під загрозою зникнення', '濒危', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('iucn_status', '6', 'Vom Aussterben bedroht', 'Critically Endangered', 'En peligro crítico', 'En danger critique', 'In pericolo critico', 'Ernstig bedreigd', 'Krytycznie zagrożony', 'Criticamente em perigo', 'Находящийся под угрозой исчезновения', 'Kritik tehlikede', 'Критично загрожений', '极危', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('iucn_status', '7', 'In der Wildnis ausgestorben', 'Extinct in the Wild', 'Extinto en estado silvestre', 'Éteint à l''état sauvage', 'Estinto in natura', 'Uitgestorven in het wild', 'Wymarły w naturze', 'Extinto na natureza', 'Исчезнувший в дикой природе', 'Doğada nesli tükenmiş', 'Зниклий у дикій природі', '野外绝灭', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('iucn_status', '8', 'Ausgestorben', 'Extinct', 'Extinto', 'Éteint', 'Estinto', 'Uitgestorven', 'Wymarły', 'Extinto', 'Вымерший', 'Nesli tükenmiş', 'Вимерлий', '绝灭', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('iucn_status', '9', 'Datenlage unzureichend', 'Data Deficient', 'Datos insuficientes', 'Données insuffisantes', 'Dati insufficienti', 'Onvoldoende data', 'Brak danych', 'Dados insuficientes', 'Недостаточно данных', 'Yetersiz veri', 'Недостатньо даних', '数据缺乏', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('iucn_status', '10', 'Nicht bewertet', 'Not Evaluated', 'No evaluado', 'Non évalué', 'Non valutato', 'Niet geëvalueerd', 'Nieoceniony', 'Não avaliado', 'Не оценивался', 'Değerlendirilmedi', 'Не оцінений', '未评估', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('iucn_trend', '1', 'Zunehmend', 'Increasing', 'En aumento', 'En augmentation', 'In aumento', 'Toenemend', 'Rosnący', 'Crescente', 'Растущий', 'Artıyor', 'Зростаючий', '增加', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('iucn_trend', '2', 'Stabil', 'Stable', 'Estable', 'Stable', 'Stabile', 'Stabiel', 'Stabilny', 'Estável', 'Стабильный', 'Kararlı', 'Стабільний', '稳定', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('iucn_trend', '3', 'Abnehmend', 'Decreasing', 'En declive', 'En déclin', 'In declino', 'Afnemend', 'Malejący', 'Decrescente', 'Убывающий', 'Azalıyor', 'Спадаючий', '减少', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('iucn_trend', '4', 'Unbekannt', 'Unknown', 'Desconocido', 'Inconnu', 'Sconosciuto', 'Onbekend', 'Nieznany', 'Desconhecido', 'Неизвестный', 'Bilinmiyor', 'Невідомий', '未知', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('location_type', '1', 'WC', 'Restroom', 'Aseos', 'Toilettes', 'Bagno', 'Toilet', 'Toaleta', 'Banheiro', 'Туалет', 'Tuvalet', 'Туалет', '厕所', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('location_type', '2', 'Wickelraum', 'Baby changing room', 'Sala de lactancia', 'Espace bébé', 'Fasciatoio', 'Verzorgingsruimte', 'Przewijak', 'Fraldário', 'Комната матери и ребёнка', 'Bebek bakım odası', 'Кімната матері та дитини', '母婴室', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('location_type', '3', 'Spielplatz', 'Playground', 'Parque infantil', 'Aire de jeux', 'Parco giochi', 'Speeltuin', 'Plac zabaw', 'Parque infantil', 'Детская площадка', 'Oyun alanı', 'Дитячий майданчик', '游乐场', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('location_type', '4', 'Restaurant', 'Restaurant', 'Restaurante', 'Restaurant', 'Ristorante', 'Restaurant', 'Restauracja', 'Restaurante', 'Ресторан', 'Restoran', 'Ресторан', '餐厅', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('location_type', '5', 'Kiosk', 'Kiosk', 'Quiosco', 'Kiosque', 'Chiosco', 'Kiosk', 'Kiosk', 'Quiosque', 'Киоск', 'Büfe', 'Кіоск', '售货亭', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('location_type', '6', 'Eis', 'Ice cream', 'Helado', 'Glace', 'Gelato', 'Ijs', 'Lody', 'Sorvete', 'Мороженое', 'Dondurma', 'Морозиво', '冰淇淋', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('location_type', '7', 'Shop', 'Shop', 'Tienda', 'Boutique', 'Negozio', 'Winkel', 'Sklep', 'Loja', 'Магазин', 'Dükkan', 'Магазин', '商店', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('location_type', '8', 'Eingang', 'Entrance', 'Entrada', 'Entrée', 'Ingresso', 'Ingang', 'Wejście', 'Entrada', 'Вход', 'Giriş', 'Вхід', '入口', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('location_type', '9', 'Ausgang', 'Exit', 'Salida', 'Sortie', 'Uscita', 'Uitgang', 'Wyjście', 'Saída', 'Выход', 'Çıkış', 'Вихід', '出口', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('location_type', '10', 'Backstube', 'Bakery', 'Panadería', 'Boulangerie', 'Panetteria', 'Bakkerij', 'Piekarnia', 'Padaria', 'Пекарня', 'Fırın', 'Пекарня', '面包店', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('location_type', '11', 'Sonstiges', 'Other', 'Otros', 'Autre', 'Altro', 'Overig', 'Inne', 'Outros', 'Другое', 'Diğer', 'Інше', '其他', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('location_type', '12', 'Museum', 'Museum', 'Museo', 'Musée', 'Museo', 'Museum', 'Muzeum', 'Museu', 'Музей', 'Müze', 'Музей', '博物馆', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('location_type', '13', 'Attraktion', 'Attraction', 'Atracción', 'Attraction', 'Attrazione', 'Attractie', 'Atrakcja', 'Atração', 'Аттракцион', 'Atraksiyon', 'Атракціон', '景点', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('location_type', '14', 'Service', 'Service', 'Servicio', 'Service', 'Servizio', 'Service', 'Serwis', 'Serviço', 'Сервис', 'Servis', 'Сервіс', '服务', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('location_type', '15', 'Behindertentoilette', 'Accessible restroom', 'Baño accesible', 'Toilettes accessibles', 'Bagno accessibile', 'Toegankelijk toilet', 'Toaleta dla niepełnosprawnych', 'Banheiro acessível', 'Туалет для инвалидов', 'Engelli tuvaleti', 'Туалет для людей з інвалідністю', '无障碍厕所', 'name', NULL, NULL, NULL);
INSERT INTO zoo.translations (entity_type, entity_id, de, en, es, fr, it, nl, pl, pt, ru, tr, uk, zh_hans, field, he, ar, ja) VALUES ('location_type', '16', 'Aussichtsplattform', 'Viewing platform', 'Plataforma de observación', 'Plateforme d''observation', 'Piattaforma di osservazione', 'Uitkijkplatform', 'Platforma widokowa', 'Plataforma de observação', 'Смотровая площадка', 'Seyir terası', 'Оглядовий майданчик', '观景台', 'name', NULL, NULL, NULL);
