"use strict";

// Run the exact pinned Postiz production entrypoints directly under PM2.
// This avoids a pnpm process per application while retaining process recovery.
require("/app/node_modules/dotenv").config({ path: "/app/.env" });

module.exports = {
  apps: [
    {
      name: "backend",
      cwd: "/app/apps/backend",
      script: "./dist/apps/backend/src/main.js",
      interpreter: "node",
      node_args: "--experimental-require-module",
      autorestart: true,
    },
    {
      name: "orchestrator",
      cwd: "/app/apps/orchestrator",
      script: "./dist/apps/orchestrator/src/main.js",
      interpreter: "node",
      node_args: "--experimental-require-module",
      autorestart: true,
    },
    {
      name: "frontend",
      cwd: "/app/apps/frontend",
      script: "/app/node_modules/next/dist/bin/next",
      args: "start -p 4200",
      interpreter: "node",
      autorestart: true,
    },
  ],
};
