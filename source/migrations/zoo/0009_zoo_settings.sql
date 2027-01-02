-- Einstellungen je Zoo: eigenes Veröffentlichungsziel und Analytics-Adresse (ZG-0092).
-- Ohne Eintrag gilt die Ablage aus der .env. Passwörter stehen nur verschlüsselt darin.
CREATE TABLE zoo.zoo_settings (
    zoo_id        integer PRIMARY KEY REFERENCES zoo.zoos(id) ON DELETE CASCADE,
    analytics_url character varying(255),
    public_url    character varying(255),
    sftp_host     character varying(255),
    sftp_port     integer,
    sftp_user     character varying(255),
    sftp_dir      character varying(255),
    sftp_password text,
    sftp_hostkey  text
);

-- Frühere Ziele, bis die Dateien dort entfernt sind.
CREATE TABLE zoo.publish_retired (
    id            integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    zoo_id        integer NOT NULL REFERENCES zoo.zoos(id) ON DELETE CASCADE,
    public_url    character varying(255) NOT NULL,
    sftp_host     character varying(255) NOT NULL,
    sftp_port     integer NOT NULL,
    sftp_user     character varying(255) NOT NULL,
    sftp_dir      character varying(255) NOT NULL,
    sftp_password text NOT NULL,
    sftp_hostkey  text NOT NULL
);
