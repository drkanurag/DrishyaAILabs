import ts from "@typescript-eslint/parser";
export default [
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
