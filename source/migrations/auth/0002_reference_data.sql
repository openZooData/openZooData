-- Stammdaten der Auth-Datenbank.

INSERT INTO auth.audit_target_types (type) VALUES ('user');
INSERT INTO auth.audit_target_types (type) VALUES ('tenant');
INSERT INTO auth.audit_target_types (type) VALUES ('zoo');
INSERT INTO auth.audit_target_types (type) VALUES ('species');
INSERT INTO auth.audit_target_types (type) VALUES ('system');
INSERT INTO auth.audit_target_types (type) VALUES ('enclosure_species');
INSERT INTO auth.audit_target_types (type) VALUES ('enclosure');
INSERT INTO auth.audit_target_types (type) VALUES ('house');
INSERT INTO auth.audit_target_types (type) VALUES ('location');
INSERT INTO auth.audit_target_types (type) VALUES ('birth');
INSERT INTO auth.audit_target_types (type) VALUES ('feeding_time');
INSERT INTO auth.audit_target_types (type) VALUES ('media');
INSERT INTO auth.audit_target_types (type) VALUES ('zoo_opening_hours');
INSERT INTO auth.audit_target_types (type) VALUES ('opening_hours');
INSERT INTO auth.audit_target_types (type) VALUES ('house_opening_hours');

INSERT INTO auth.system_settings (key, value, value_type, updated_by, updated_at) VALUES ('admin_access_token_minutes', '480', 'int', NULL, '2026-06-08 17:08:09.126296+00');
INSERT INTO auth.system_settings (key, value, value_type, updated_by, updated_at) VALUES ('admin_refresh_token_days', '30', 'int', NULL, '2026-06-08 17:08:09.126296+00');
INSERT INTO auth.system_settings (key, value, value_type, updated_by, updated_at) VALUES ('admin_invite_token_minutes', '1440', 'int', NULL, '2026-06-08 17:08:09.126296+00');
INSERT INTO auth.system_settings (key, value, value_type, updated_by, updated_at) VALUES ('admin_password_reset_minutes', '60', 'int', NULL, '2026-06-08 17:08:09.126296+00');
INSERT INTO auth.system_settings (key, value, value_type, updated_by, updated_at) VALUES ('audit_online_months', '24', 'int', NULL, '2026-06-08 17:08:09.126296+00');
INSERT INTO auth.system_settings (key, value, value_type, updated_by, updated_at) VALUES ('audit_archive_years', '6', 'int', NULL, '2026-06-08 17:08:09.126296+00');
INSERT INTO auth.system_settings (key, value, value_type, updated_by, updated_at) VALUES ('audit_ip_anonymize_days', '30', 'int', NULL, '2026-06-08 17:08:09.126296+00');
INSERT INTO auth.system_settings (key, value, value_type, updated_by, updated_at) VALUES ('technical_log_retention_days', '90', 'int', NULL, '2026-06-08 17:08:09.126296+00');
INSERT INTO auth.system_settings (key, value, value_type, updated_by, updated_at) VALUES ('publish_log_retention_months', '24', 'int', NULL, '2026-06-08 17:08:09.126296+00');
INSERT INTO auth.system_settings (key, value, value_type, updated_by, updated_at) VALUES ('publish_notification_enabled', 'true', 'bool', NULL, '2026-06-08 17:08:09.126296+00');
INSERT INTO auth.system_settings (key, value, value_type, updated_by, updated_at) VALUES ('publish_error_email_enabled', 'true', 'bool', NULL, '2026-06-08 17:08:09.126296+00');
