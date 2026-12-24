// Flat ESLint config for all TypeScript/React code in the monorepo.
// (Biome was the first choice but its native binary is blocked by Windows
// Application Control on the primary dev machine — see TD-009.)
import js from "@eslint/js";
import nextPlugin from "@next/eslint-plugin-next";
import jsxA11y from "eslint-plugin-jsx-a11y";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

export default tseslint.config(
  {
    ignores: [
      "**/node_modules/**",
      "**/.next/**",
      "**/.expo/**",
      "**/dist-check/**",
      "apps/api/**",
      "assets/**",
      "**/next-env.d.ts",
      "**/expo-env.d.ts",
    ],
  },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    languageOptions: { globals: { ...globals.browser, ...globals.node } },
    rules: {
      "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_", varsIgnorePattern: "^_" }],
      "@typescript-eslint/consistent-type-imports": ["error", { fixStyle: "inline-type-imports" }],
      "no-console": ["warn", { allow: ["warn", "error"] }],
    },
  },
  {
    files: ["**/*.{ts,tsx}"],
    plugins: { "react-hooks": reactHooks },
    rules: { "react-hooks/rules-of-hooks": "error", "react-hooks/exhaustive-deps": "warn" },
  },
  {
    files: ["apps/web/**/*.tsx", "apps/marketing/**/*.tsx", "packages/ui/**/*.tsx"],
    ...jsxA11y.flatConfigs.recommended,
    rules: {
      ...jsxA11y.flatConfigs.recommended.rules,
      // A checkbox label with a title and a hint is nested deeper than the default of 2.
      "jsx-a11y/label-has-associated-control": ["error", { depth: 5 }],
      "jsx-a11y/no-noninteractive-tabindex": ["error", { roles: ["region"], tags: [], allowExpressionValues: true }],
    },
  },
  {
    files: ["apps/web/**", "apps/marketing/**"],
    plugins: { "@next/next": nextPlugin },
    rules: {
      ...nextPlugin.configs.recommended.rules,
      ...nextPlugin.configs["core-web-vitals"].rules,
      // App Router only; this rule targets the legacy pages/ directory.
      "@next/next/no-html-link-for-pages": "off",
    },
  },
  {
    files: ["scripts/**", "packages/*/scripts/**"],
    rules: { "no-console": "off" },
  },
  {
    files: ["**/*.cjs", "apps/mobile/metro.config.js"],
    languageOptions: { sourceType: "commonjs" },
    rules: { "@typescript-eslint/no-require-imports": "off" },
  },
);
