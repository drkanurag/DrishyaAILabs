import nextPlugin from "@next/eslint-plugin-next";
import ts from "@typescript-eslint/parser";
export default [
  {
    plugins: { "@next/next": nextPlugin },
    rules: { ...nextPlugin.configs.recommended.rules },
  },
  {
    files: ["**/*.tsx", "**/*.ts"],
    languageOptions: {
      parser: ts,
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    rules: {
      "no-debugger": "error",
      "no-unreachable": "error",
      "no-dupe-keys": "error",
      "no-constant-condition": "error",
      "no-empty": ["error", { allowEmptyCatch: true }],
    },
  },
];
