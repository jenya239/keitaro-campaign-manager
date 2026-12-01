import { execFileSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));

export default function globalSetup(): void {
  const python = process.env.PYTHON ?? "python3";
  execFileSync(python, [path.join(here, "reset_db.py")], {
    stdio: "inherit",
    env: process.env,
  });
}
