-- Additive Postiz 2.26.0 schema change. Run only against a disposable test DB
-- until backup/restore and release approval are complete. Execute via psql
-- without wrapping this file in a transaction: CREATE INDEX CONCURRENTLY cannot
-- run inside a transaction block.
SET lock_timeout = '5s';
SET statement_timeout = '30min';

ALTER TABLE "User" ADD COLUMN IF NOT EXISTS "timezoneName" TEXT;

CREATE INDEX CONCURRENTLY IF NOT EXISTS "User_providerId_providerName_idx"
    ON "User" ("providerId", "providerName");
CREATE INDEX CONCURRENTLY IF NOT EXISTS "Post_publishDate_state_deletedAt_parentPostId_integrationId_idx"
    ON "Post" ("publishDate", "state", "deletedAt", "parentPostId", "integrationId", "organizationId", "creationMethod");
CREATE INDEX CONCURRENTLY IF NOT EXISTS "Post_organizationId_publishDate_idx"
    ON "Post" ("organizationId", "publishDate");
CREATE INDEX CONCURRENTLY IF NOT EXISTS "Notifications_organizationId_createdAt_deletedAt_idx"
    ON "Notifications" ("organizationId", "createdAt", "deletedAt");
CREATE INDEX CONCURRENTLY IF NOT EXISTS "Errors_createdAt_platform_idx"
    ON "Errors" ("createdAt", "platform");
