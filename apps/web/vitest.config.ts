import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  test: {
    include: ["tests/unit/**/*.test.{ts,tsx}"],
    environment: "node",
    setupFiles: ["tests/unit/setup.ts"],
    // Only with --coverage, as CI runs it (#613). A file that no test imports counts as 0 %.
    // Raise a minimum when the figure rises; never exclude a file to reach it.
    coverage: {
      include: ["src/**/*.{ts,tsx}", "../../packages/ui/src/**/*.{ts,tsx}"],
      exclude: ["**/*.d.ts"],
      allowExternal: true, // the shared components are tested here
      reporter: ["text-summary"],
      thresholds: { statements: 83, branches: 75, functions: 80, lines: 84 },
    },
  },
});
