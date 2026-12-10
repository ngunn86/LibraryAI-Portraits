-- 0002: SRC-08's medium and size in bytes on the rights log (F-32 ruling, 2026-12-09).
-- Additive: two nullable columns; the pre-check fills `medium`, the download fills `bytes`.

ALTER TABLE candidates ADD COLUMN medium TEXT;
ALTER TABLE candidates ADD COLUMN bytes INTEGER;
