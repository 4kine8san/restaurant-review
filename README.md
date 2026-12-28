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

```sh
cd frontend
npm run lint          # ESLint
npm run format        # Prettier で整形
npm run format:check  # 整形済みかの確認のみ
```
