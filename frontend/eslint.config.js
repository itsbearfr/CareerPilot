import js from '@eslint/js'
import ts from 'typescript-eslint'
import vue from 'eslint-plugin-vue'

export default [
  { ignores: ['dist/**', 'coverage/**', 'node_modules/**'] },
  js.configs.recommended,
  ...ts.configs.recommended,
  ...vue.configs['flat/essential'],
  {
    files: ['**/*.vue'],
    languageOptions: {
      parserOptions: { parser: ts.parser },
      globals: Object.fromEntries(
        'window document AbortController File Event HTMLDialogElement HTMLElement MouseEvent PageTransitionEvent HTMLCanvasElement ResizeObserver setTimeout clearTimeout KeyboardEvent HTMLInputElement HTMLTextAreaElement'
          .split(' ')
          .map((name) => [name, 'readonly']),
      ),
    },
    rules: { 'vue/multi-word-component-names': 'off', 'vue/no-v-html': 'error' },
  },
  {
    files: ['**/*.mjs'],
    languageOptions: {
      globals: {
        process: 'readonly',
        document: 'readonly',
        window: 'readonly',
        performance: 'readonly',
        requestAnimationFrame: 'readonly',
        PerformanceObserver: 'readonly',
        console: 'readonly',
      },
    },
  },
]
