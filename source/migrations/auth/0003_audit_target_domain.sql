-- Uploads zu Bereichen werden mit target_type 'domain' protokolliert; ohne den
-- Eintrag ging das Audit dafür verloren.
INSERT INTO auth.audit_target_types (type) VALUES ('domain') ON CONFLICT DO NOTHING;
