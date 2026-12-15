import { copyFileSync, existsSync, mkdirSync, readFileSync, rmSync } from "node:fs"
import { dirname, join } from "node:path"

// The Docker web stage only gets web/. Keep these snapshots in Git for that build.
const root = dirname(import.meta.dirname)
const content = join(root, "web/src/content")
const documents = JSON.parse(readFileSync(join(content, "documents.json"), "utf8"))

for (const { path } of documents) {
  const source = join(root, path)
  const target = join(content, path)
  if (path === "docs/ARCHITECTURE.md" && !existsSync(source)) {
    rmSync(target, { force: true })
    continue
  }
  mkdirSync(dirname(target), { recursive: true })
  copyFileSync(source, target)
}
