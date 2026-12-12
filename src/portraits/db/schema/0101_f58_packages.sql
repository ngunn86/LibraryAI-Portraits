-- F-58: what F-04's packages table lacks for delivery packages and answers (OUT-15): the request
-- a package answers, its version N (<portrait_id>-v<N>) and the SHA-256 of its manifest.json.
ALTER TABLE packages ADD COLUMN request_id TEXT;
ALTER TABLE packages ADD COLUMN version INTEGER;
ALTER TABLE packages ADD COLUMN manifest_sha256 TEXT;
