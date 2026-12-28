# restaurant-review
レストランレビュー管理プロダクト

# 思想や仕様
ADR.mdに記載しています

## 品質チェック

push するたびに GitHub Actions(`.github/workflows/ci.yml`)が次のチェックを実行します。push 前に手元でも確認できます。

```sh
pip install -r backend/requirements-dev.txt
ruff check --fix .   # lint(自動修正あり)
ruff format .        # 整形
cd backend && pytest # テスト
```

MCP サーバー(`tools/gemini_mcp_server.py`)は依存パッケージを分けています。Gemini の API キーは `backend/.env` の `GEMINI_API_KEY` に設定します(`.gitignore` の対象)。
Claude Code ではこのリポジトリのフォルダーで起動し、初回の確認で `gemini` を承認すると使えます(設定は `.mcp.json`)。

```sh
pip install -r tools/requirements_mcp.txt pytest
pytest tools/tests   # 起動とツール一覧の確認(API キー不要)
```

```sh
cd frontend
npm run lint          # ESLint
npm run format        # Prettier で整形
npm run format:check  # 整形済みかの確認のみ
npm test              # テスト
```
