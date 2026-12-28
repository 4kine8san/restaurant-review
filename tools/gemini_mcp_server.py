#!/usr/bin/env python3
"""Gemini MCP server for the restaurant-review project."""

import os
from pathlib import Path

import google.generativeai as genai
import truststore
from dotenv import load_dotenv
from mcp.server import MCPServer

# ウイルス対策ソフトなどが HTTPS 通信を検査する環境でも接続できるよう、OS の証明書ストアで検証する
truststore.inject_into_ssl()

# API キーはアプリ本体と同じ backend/.env で管理する(設定済みの環境変数を優先)
load_dotenv(Path(__file__).resolve().parent.parent / "backend" / ".env")

mcp = MCPServer("gemini")


def _model(model_name: str = "gemini-3.5-flash") -> genai.GenerativeModel:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set (backend/.env or environment variable)")
    # 既定の gRPC は OS の証明書ストアを使えないため REST で通信する
    genai.configure(api_key=key, transport="rest")
    return genai.GenerativeModel(model_name)


@mcp.tool()
def ask_gemini(prompt: str) -> str:
    """Ask Gemini anything. Use for general-purpose queries."""
    return _model().generate_content(prompt).text


@mcp.tool()
def analyze_restaurant(name: str, genre: str, score: str, memo: str) -> str:
    """Analyze a restaurant and return a Japanese summary with highlights and suggestions.

    Args:
        name: Restaurant name.
        genre: Genre (e.g. イタリアン, 和食).
        score: Overall score string (e.g. "4.2 / 5.0").
        memo: Free-text review notes stored in the DB.
    """
    prompt = (
        "以下のレストランデータを分析し、特徴・おすすめポイント・改善点を"
        "日本語200字以内で簡潔に答えてください。\n"
        f"店名: {name}\nジャンル: {genre}\n総合スコア: {score}\nメモ: {memo}"
    )
    return _model().generate_content(prompt).text


@mcp.tool()
def suggest_tags(name: str, description: str) -> str:
    """Suggest genre and scene tags for a restaurant in JSON format.

    Args:
        name: Restaurant name.
        description: Any descriptive text about the restaurant.
    """
    prompt = (
        f"レストラン「{name}」の説明: {description}\n"
        "このレストランに合うジャンルタグとシーンタグを JSON で返してください。\n"
        '形式: {"genre": ["..."], "scene": ["..."]}'
    )
    return _model().generate_content(prompt).text


if __name__ == "__main__":
    mcp.run()
