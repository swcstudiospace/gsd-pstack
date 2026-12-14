CREATE DATABASE IF NOT EXISTS core_checkpoint;
CREATE TABLE IF NOT EXISTS core_checkpoint.checkpoint_records (checkpoint_id STRING, resource STRING, digest STRING, payload STRING, created_at TIMESTAMP);
