-- ZooMap zeigt den QR-Scanner nur, wenn der Zoo ihn einschaltet.
ALTER TABLE zoo.zoos ADD COLUMN qr_code_enable boolean NOT NULL DEFAULT false;
