-- The stored total, kept right by triggers, so the byte cap (putBlob) reads one row instead of adding up every
-- file for every upload: D1's free plan allows 5M rows read a day, and one publish used up to 500k of them.
CREATE TABLE catalog_usage (
  one   INTEGER PRIMARY KEY CHECK (one = 1),
  bytes INTEGER NOT NULL
);

CREATE TRIGGER catalog_blobs_added AFTER INSERT ON catalog_blobs
BEGIN
  UPDATE catalog_usage SET bytes = bytes + NEW.bytes WHERE one = 1;
END;

CREATE TRIGGER catalog_blobs_removed AFTER DELETE ON catalog_blobs
BEGIN
  UPDATE catalog_usage SET bytes = bytes - OLD.bytes WHERE one = 1;
END;

CREATE TRIGGER catalog_blobs_resized AFTER UPDATE OF bytes ON catalog_blobs
BEGIN
  UPDATE catalog_usage SET bytes = bytes - OLD.bytes + NEW.bytes WHERE one = 1;
END;

INSERT INTO catalog_usage (one, bytes) SELECT 1, COALESCE(SUM(bytes), 0) FROM catalog_blobs;

-- Sources are looked up by file (source(), sweepCatalog()); the primary key starts with the item.
CREATE INDEX catalog_versions_sha ON catalog_versions (sha);
