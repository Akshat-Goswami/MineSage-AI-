import { defineConfig } from "vitest/config";
import path from "node:path";
import { fileURLToPath } from "node:url";
const projectDir = path.dirname(fileURLToPath(import.meta.url));
export default defineConfig({ oxc: { jsx: { runtime: "automatic" } }, test: { environment: "jsdom", setupFiles: ["./src/test/setup.ts"] }, resolve: { alias: { "@": path.resolve(projectDir, "src") } } });
