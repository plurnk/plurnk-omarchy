// {§boundary} Specification tag declaration, citation, and witness validator.
import { readdir, readFile } from "node:fs/promises";
import { join, relative } from "node:path";

const HEADING_DECL = /^(#{2,4})\s+(§[a-z0-9]+(?:-[a-z0-9]+)*)\s+\S+/u;
const BARE_TAG_HEADING = /^(#{2,4})\s+(§[a-z0-9-]+)\s*$/u;
const CITATION = /\{(§[a-z0-9]+(?:-[a-z0-9]+)*)\}/gu;

const stripMarkdownCode = (markdown) => {
    const withoutFences = markdown.replace(/^(`{3,}|~{3,}).*?^\1\s*$/gmsu, "");
    return withoutFences.replace(/`[^`\n]+`/gu, "");
};

const walkFiles = async (rootDir, current = rootDir, acc = []) => {
    const entries = await readdir(current, { withFileTypes: true });
    for (const entry of entries) {
        if (entry.name === ".git" || entry.name === "node_modules" || entry.name === "__pycache__") {
            continue;
        }
        const full = join(current, entry.name);
        if (entry.isDirectory()) {
            await walkFiles(rootDir, full, acc);
        } else if (entry.isFile()) {
            acc.push(full);
        }
    }
    return acc;
};

export const checkRepositorySpecs = async (rootDir) => {
    const errors = [];
    const specPath = join(rootDir, "SPEC.md");
    const specSource = await readFile(specPath, "utf8");
    const declared = new Map();

    const cleanedSpecLines = stripMarkdownCode(specSource).split(/\r?\n/);
    for (let i = 0; i < cleanedSpecLines.length; i += 1) {
        const line = cleanedSpecLines[i];
        if (BARE_TAG_HEADING.test(line)) {
            errors.push(`SPEC.md:${i + 1}: tag-only heading is invalid (${line.trim()})`);
            continue;
        }
        const match = HEADING_DECL.exec(line);
        if (match) {
            const tag = match[2];
            if (declared.has(tag)) {
                errors.push(`SPEC.md:${i + 1}: duplicate tag declaration '${tag}'`);
            } else {
                declared.set(tag, `SPEC.md:${i + 1}`);
            }
        } else if (/(?:^|\s)§[a-z][a-z0-9-]*/u.test(line) && !line.includes("{§")) {
            errors.push(`SPEC.md:${i + 1}: bare tag outside heading declaration (${line.trim()})`);
        }
    }

    if (declared.size === 0) {
        errors.push("SPEC.md: must declare at least one §lowercase-kebab heading tag");
    }

    const implWitnesses = new Set();
    const testWitnesses = new Set();
    const files = await walkFiles(rootDir);

    for (const file of files) {
        const rel = relative(rootDir, file).replaceAll("\\", "/");
        if (rel.endsWith(".png") || rel.endsWith(".ico")) continue;
        const content = await readFile(file, "utf8");
        const scanSource = rel.endsWith(".md") ? stripMarkdownCode(content) : content;
        for (const match of scanSource.matchAll(CITATION)) {
            const tag = match[1];
            if (!declared.has(tag)) {
                errors.push(`${rel}: unresolved citation '{${tag}}'`);
                continue;
            }
            if (rel.startsWith("test/")) {
                testWitnesses.add(tag);
            } else if (rel !== "SPEC.md" && !rel.endsWith(".md")) {
                implWitnesses.add(tag);
            }
        }
    }

    for (const tag of declared.keys()) {
        if (!implWitnesses.has(tag)) {
            errors.push(`${tag}: missing implementation witness outside SPEC.md/test/`);
        }
        if (!testWitnesses.has(tag)) {
            errors.push(`${tag}: missing test witness under test/`);
        }
    }

    return { declared: [...declared.keys()], errors };
};

if (import.meta.main) {
    const rootDir = process.argv[2] ?? process.cwd();
    const { declared, errors } = await checkRepositorySpecs(rootDir);
    if (errors.length > 0) {
        for (const err of errors) console.error(`spec-check: ${err}`);
        process.exit(1);
    }
    console.log(`spec-check: ok (${declared.length} tags verified)`);
}
