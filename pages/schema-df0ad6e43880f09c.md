<!-- openwiki:v1 {"module":"schema","sourcesHash":"cbe59e384f5f555e9bc68509f5c7562c6de822c26636bd2bcaf7268875787fe3","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["schema/databend_checkpoint.sql"]} -->
# schema

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module creates the Databend database and table that hold checkpoint records.

## Interface

`schema/databend_checkpoint.sql` defines database `core_checkpoint` and table `core_checkpoint.checkpoint_records` with columns `checkpoint_id` (`STRING`), `resource` (`STRING`), `digest` (`STRING`), `payload` (`STRING`), and `created_at` (`TIMESTAMP`). No callers are shown in the provided source.

## Contracts

Both creation statements use `IF NOT EXISTS`, so each creates its object only when it does not already exist and leaves an existing object unchanged. The table definition shows no `PRIMARY KEY`, `UNIQUE`, `NOT NULL`, `DEFAULT`, or `CHECK` constraints, and no indexes or partitions.

## Connections

The SQL depends on a Databend-compatible execution environment that supports `CREATE DATABASE`, `CREATE TABLE`, and the `STRING` and `TIMESTAMP` types. No other files, services, or configuration are referenced in the provided source.

## Review notes

Check that any change to database name, table name, column names, column order, or column types matches the code that reads and writes `checkpoint_records`, which is not shown here. Check whether changes are expected to affect already-created tables, since `IF NOT EXISTS` does not alter an existing table.

<!-- openwiki:generated -->

## Files

- `schema/databend_checkpoint.sql`
