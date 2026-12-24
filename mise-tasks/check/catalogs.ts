#!/usr/bin/env node
//MISE description="Every catalog is what its sources give, word for word, and valid OSCAL for trestle"
// Checks the sources/ and catalogs/ of the project it runs in, with the tools of the repository this file is in:
// cocreiamo/compliance itself, or another repository that includes this folder of tasks at a pinned commit (README,
// "Catalogs kept elsewhere"). The Python packages are those of uv.lock here, whichever project is checked.
import { spawnSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

const tools = resolve(import.meta.dirname, "../..");
const project = process.env.MISE_PROJECT_ROOT ?? process.cwd();

/** Ends the task with one line that says what to correct. */
function fail(message: string): never {
    console.error(process.env.GITHUB_ACTIONS ? `::error::${message}` : message);
    process.exit(1);
}

/** Starts a program of the locked Python packages, without a shell, in the project. */
function python(what: string, args: string[]): void {
    const result = spawnSync("uv", ["run", "--project", tools, "--locked", ...args], { cwd: project, stdio: "inherit" });
    if (result.error) fail(`uv did not start: ${result.error.message}. \`mise install\` brings it`);
    if (result.status !== 0) fail(`check:catalogs: ${what} failed, see above`);
}

// A reader of PDF stops when pdftotext is not the version its source.json names; without pdftotext it could not say so.
const sources = join(project, "sources");
const versions = new Set(
    (existsSync(sources) ? readdirSync(sources) : [])
        .map((name) => join(sources, name, "source.json"))
        .filter((path) => existsSync(path))
        .map((path) => (JSON.parse(readFileSync(path, "utf8")) as { pdftotext?: string }).pdftotext)
        .filter((version) => version !== undefined),
);
if (versions.size > 0 && spawnSync("pdftotext", ["-v"]).error) {
    fail(`pdftotext is not here, and catalogs made from PDF need its version ${[...versions].join(", ")}: \`mise install\` brings it where mise.toml has "conda:poppler"`);
}

python("tools/build.py check", ["python", join(tools, "tools/build.py"), "--root", project, "check"]);
python("trestle validate", ["trestle", "validate", "--all"]);
