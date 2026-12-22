// {§packaging-lifecycle} Deterministic updater for Arch AUR (`plurnk-bin`) and `omarchy-pkgs` (`plurnk`) PKGBUILDs.
import { createHash } from "node:crypto";
import { readFile, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const REGISTRY_BASE = "https://registry.npmjs.org/@plurnk/plurnk";
const OMARCHY_PKGBUILD = resolve(ROOT, "packaging", "omarchy-pkgs", "pkgbuilds", "plurnk", "PKGBUILD");
const AUR_PKGBUILD = resolve(ROOT, "packaging", "aur", "plurnk-bin", "PKGBUILD");
const AUR_SRCINFO = resolve(ROOT, "packaging", "aur", "plurnk-bin", ".SRCINFO");
const SEMVER_RE = /^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/u;
const SHA256_RE = /^[0-9a-f]{64}$/u;

export const verifyTarballIntegrity = (bytes, dist) => {
    if (typeof dist?.shasum === "string" && dist.shasum.length > 0) {
        const actualSha1 = createHash("sha1").update(bytes).digest("hex");
        if (actualSha1 !== dist.shasum) {
            throw new Error(`Tarball SHA-1 mismatch: expected ${dist.shasum}, got ${actualSha1}`);
        }
    }
    if (typeof dist?.integrity === "string" && dist.integrity.startsWith("sha512-")) {
        const actualIntegrity = `sha512-${createHash("sha512").update(bytes).digest("base64")}`;
        if (actualIntegrity !== dist.integrity) {
            throw new Error(`Tarball SHA-512 integrity mismatch: expected ${dist.integrity}, got ${actualIntegrity}`);
        }
    }
    return createHash("sha256").update(bytes).digest("hex");
};

export const fetchReleaseMetadata = async (selector = "latest", fetchImpl = globalThis.fetch) => {
    const metaRes = await fetchImpl(`${REGISTRY_BASE}/${encodeURIComponent(selector)}`);
    if (!metaRes.ok) {
        throw new Error(`Registry metadata request failed (${metaRes.status}) for @plurnk/plurnk@${selector}`);
    }
    const manifest = await metaRes.json();
    const version = manifest?.version;
    const url = manifest?.dist?.tarball;
    if (typeof version !== "string" || !SEMVER_RE.test(version)) {
        throw new Error(`Unexpected registry version for @plurnk/plurnk@${selector}: ${String(version)}`);
    }
    if (typeof url !== "string" || url !== `${REGISTRY_BASE}/-/plurnk-${version}.tgz`) {
        throw new Error(`Unexpected npm tarball URL: ${String(url)}`);
    }
    const tgzRes = await fetchImpl(url);
    if (!tgzRes.ok) {
        throw new Error(`Tarball download failed (${tgzRes.status}): ${url}`);
    }
    const bytes = Buffer.from(await tgzRes.arrayBuffer());
    const sha256 = verifyTarballIntegrity(bytes, manifest.dist);
    return { version, url, sha256 };
};

export const updatePkgbuildSource = (source, { version, sha256, pkgdesc }) => {
    if (!SEMVER_RE.test(version)) throw new Error(`Invalid pkgver: ${String(version)}`);
    if (!SHA256_RE.test(sha256)) throw new Error(`Invalid SHA-256 hex digest: ${String(sha256)}`);
    let next = source
        .replace(/^pkgver=.*$/mu, `pkgver=${version}`)
        .replace(/^pkgrel=.*$/mu, "pkgrel=1")
        .replace(/^sha256sums=\('[0-9a-f]{64}'\)$/mu, `sha256sums=('${sha256}')`);
    if (typeof pkgdesc === "string") {
        next = next.replace(/^pkgdesc=".*"$/mu, `pkgdesc="${pkgdesc}"`);
    }
    return next;
};

export const renderAurPlurnkBinSrcinfo = ({ version, sha256 }) => {
    if (!SEMVER_RE.test(version)) throw new Error(`Invalid pkgver: ${String(version)}`);
    if (!SHA256_RE.test(sha256)) throw new Error(`Invalid SHA-256 hex digest: ${String(sha256)}`);
    return `pkgbase = plurnk-bin
\tpkgdesc = Plurnk terminal, web, and ACPv2 agentic operating environment (prebuilt npm release)
\tpkgver = ${version}
\tpkgrel = 1
\turl = https://github.com/plurnk/plurnk
\tarch = x86_64
\tarch = aarch64
\tarch = riscv64
\tarch = loong64
\tlicense = MIT
\tlicense = Apache-2.0
\tmakedepends = npm
\tdepends = nodejs>=26
\tdepends = glibc
\tdepends = gcc-libs
\toptdepends = plurnk-omarchy: Omarchy Quickshell bar widget, theme sync, and local model integration
\toptdepends = git: repository membership and working-tree status
\toptdepends = ripgrep: fast workspace search
\tprovides = plurnk=${version}
\tprovides = plurnk-service
\tconflicts = plurnk
\tconflicts = plurnk-git
\tnoextract = plurnk-${version}.tgz
\toptions = !strip
\toptions = !debug
\tsource = plurnk-${version}.tgz::https://registry.npmjs.org/@plurnk/plurnk/-/plurnk-${version}.tgz
\tsha256sums = ${sha256}
\tdepends_x86_64 = libxcb
\tdepends_aarch64 = libxcb

pkgname = plurnk-bin
`;
};

export const updatePkgbuilds = async ({ version, sha256, rootDir = ROOT }) => {
    const omarchyPath = resolve(rootDir, "packaging", "omarchy-pkgs", "pkgbuilds", "plurnk", "PKGBUILD");
    const aurPath = resolve(rootDir, "packaging", "aur", "plurnk-bin", "PKGBUILD");
    const srcinfoPath = resolve(rootDir, "packaging", "aur", "plurnk-bin", ".SRCINFO");

    const omarchyRaw = await readFile(omarchyPath, "utf8");
    const aurRaw = await readFile(aurPath, "utf8");

    await writeFile(
        omarchyPath,
        updatePkgbuildSource(omarchyRaw, {
            version,
            sha256,
            pkgdesc: "Plurnk terminal, web, and ACPv2 agentic operating environment",
        }),
        "utf8",
    );
    await writeFile(
        aurPath,
        updatePkgbuildSource(aurRaw, {
            version,
            sha256,
            pkgdesc: "Plurnk terminal, web, and ACPv2 agentic operating environment (prebuilt npm release)",
        }),
        "utf8",
    );
    await writeFile(srcinfoPath, renderAurPlurnkBinSrcinfo({ version, sha256 }), "utf8");
};

if (import.meta.main) {
    const selector = process.argv[2] ?? "latest";
    const { version, sha256 } = await fetchReleaseMetadata(selector);
    await updatePkgbuilds({ version, sha256, rootDir: ROOT });
    console.log(`Updated plurnk & plurnk-bin PKGBUILDs -> @plurnk/plurnk@${version} (${sha256})`);
}
