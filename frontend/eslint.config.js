/**
 * Configuração do ESLint, ferramenta que analisa o código em busca de erros
 * e más práticas (executada com `npm run lint`).
 */
import js from '@eslint/js'
import globals from 'globals'
import react from 'eslint-plugin-react'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'

export default [
  // Pastas ignoradas: build gerado e dependências instaladas.
  { ignores: ['dist', 'node_modules'] },
  {
    // Aplica as regras a todos os arquivos JavaScript e JSX do projeto.
    files: ['**/*.{js,jsx}'],
    // Código moderno (módulos ES e JSX) executado no navegador.
    languageOptions: {
      ecmaVersion: 2022,
      globals: globals.browser,
      parserOptions: { ecmaVersion: 'latest', ecmaFeatures: { jsx: true }, sourceType: 'module' },
    },
    plugins: { react, 'react-hooks': reactHooks, 'react-refresh': reactRefresh },
    settings: { react: { version: '18.3' } },
    rules: {
      // Conjuntos de regras recomendadas: JavaScript, React, novo JSX (sem importar React) e hooks.
      ...js.configs.recommended.rules,
      ...react.configs.recommended.rules,
      ...react.configs['jsx-runtime'].rules,
      ...reactHooks.configs.recommended.rules,
      // Ajustes do projeto:
      // - prop-types desligado: o projeto não usa PropTypes.
      // - only-export-components desligado: alguns arquivos exportam componentes e funções juntos.
      // - exhaustive-deps desligado: as dependências dos hooks são escolhidas manualmente.
      // - variáveis não usadas geram erro, exceto parâmetros iniciados por "_".
      'react/prop-types': 'off',
      'react-refresh/only-export-components': 'off',
      'react-hooks/exhaustive-deps': 'off',
      'no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
    },
  },
]
