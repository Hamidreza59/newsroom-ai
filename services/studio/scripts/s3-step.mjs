#!/usr/bin/env node
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, readdirSync, statSync, createWriteStream, createReadStream } from "node:fs";
import { dirname, join, relative, sep } from "node:path";
import { pipeline } from "node:stream/promises";
import { GetObjectCommand, ListObjectsV2Command, PutObjectCommand, S3Client } from "@aws-sdk/client-s3";

const argv = process.argv.slice(2);
const sep2 = argv.indexOf("--");
const opts = sep2 < 0 ? argv : argv.slice(0, sep2);
const rawCommand = sep2 < 0 ? [] : argv.slice(sep2 + 1);

const pulls = [];
let date = process.env.DATE;
for (let i = 0; i < opts.length; i++) {
  if (opts[i] === "--date") date = opts[++i];
  else if (opts[i] === "--pull") pulls.push(opts[++i]);
  else if (opts[i] === "--push") pulls.push(`push:${opts[++i]}`);
  else {
    console.error(`unknown option ${opts[i]}`);
    process.exit(2);
  }
}
if (!date) date = new Date().toLocaleDateString("en-CA", { timeZone: "America/New_York" });
const command = rawCommand.map((c) => c.replaceAll("{date}", date));
if (command.length === 0) {
  console.error("usage: s3-step.mjs [--date D] [--pull episodes] [--push episodes] -- <command...>");
  process.exit(2);
}

const outDir = process.env.OUT_DIR ?? "out";
const episode = join(outDir, date);
const prefix = `episodes/${date}/`;

const snapshot = (root) => {
  const snap = new Map();
  const walk = (dir) => {
    if (!existsSync(dir)) return;
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const path = join(dir, entry.name);
      if (entry.isDirectory()) walk(path);
      else {
        const st = statSync(path);
        snap.set(relative(root, path).split(sep).join("/"), `${st.size}:${st.mtimeMs}`);
      }
    }
  };
  walk(root);
  return snap;
};

const run = () => spawnSync(command[0], command.slice(1), { stdio: "inherit" }).status ?? 1;

if (process.env.SKIP_S3 === "true") process.exit(run());

const bucket = process.env.CONTENT_BUCKET;
if (!bucket) {
  console.error("CONTENT_BUCKET is required unless SKIP_S3=true");
  process.exit(2);
}
const s3 = new S3Client({});

const listKeys = async () => {
  const keys = [];
  let token;
  do {
    const page = await s3.send(new ListObjectsV2Command({ Bucket: bucket, Prefix: prefix, ContinuationToken: token }));
    keys.push(...(page.Contents ?? []).map((o) => o.Key));
    token = page.NextContinuationToken;
  } while (token);
  return keys;
};

if (pulls.includes("episodes")) {
  for (const key of await listKeys()) {
    const rel = key.slice(prefix.length);
    if (!rel || rel.endsWith("/")) continue;
    const target = join(episode, rel);
    mkdirSync(dirname(target), { recursive: true });
    const res = await s3.send(new GetObjectCommand({ Bucket: bucket, Key: key }));
    await pipeline(res.Body, createWriteStream(target));
  }
}

const before = snapshot(episode);
let code = run();

if (pulls.includes("push:episodes")) {
  try {
    for (const [rel, sig] of snapshot(episode)) {
      if (before.get(rel) === sig) continue;
      await s3.send(new PutObjectCommand({
        Bucket: bucket,
        Key: `${prefix}${rel}`,
        Body: createReadStream(join(episode, rel)),
        ContentLength: statSync(join(episode, rel)).size,
      }));
    }
  } catch (err) {
    console.error("upload failed:", err);
    code ||= 1;
  }
}
process.exit(code);
