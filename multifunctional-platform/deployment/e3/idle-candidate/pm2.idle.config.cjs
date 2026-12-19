"use strict";

// This candidate preserves each Postiz package's production start command,
// while passing its executable directly to PM2 instead of spawning pnpm.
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
      script: "./node_modules/.bin/next",
      args: "start -p 4200",
      interpreter: "node",
      autorestart: true,
    },
  ],
};
