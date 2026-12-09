import { spawnSync } from "node:child_process";
import * as path from "node:path";
import { expect, it } from "vitest";

const script = path.join(__dirname, "..", "..", "services", "studio", "scripts", "s3-step.mjs");

it("studio s3-step.mjs parses", () => {
  expect(spawnSync("node", ["--check", script]).status).toBe(0);
});

it("studio s3-step.mjs runs the command with {date} when SKIP_S3=true", () => {
  const res = spawnSync("node", [script, "--date", "2026-01-02", "--", "echo", "d={date}"], {
    env: { PATH: process.env.PATH, SKIP_S3: "true" },
    encoding: "utf8",
  });
  expect(res.stdout.trim()).toBe("d=2026-01-02");
});
