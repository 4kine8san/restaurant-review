import { AxiosError, CanceledError, type AxiosResponse } from "axios";
import { beforeEach, expect, it, vi } from "vitest";
import client from "./client";

beforeEach(() => void vi.spyOn(console, "error").mockImplementation(() => {}));

it.each([
  ["サーバーの説明がある", { status: 404, data: { error: "見つかりません" } }, "見つかりません"],
  [
    "項目ごとの説明がある",
    { status: 400, data: { error: "入力値が不正です", details: { stars: "5以下" } } },
    "入力値が不正です\n・stars: 5以下",
  ],
  [
    "説明がない",
    { status: 502, data: "<html>" },
    "通信エラーが発生しました (HTTP 502: GET /stats/)",
  ],
  ["応答がない", undefined, "サーバーに接続できません (GET /stats/)"],
])("%s場合のエラーメッセージ", async (_name, response, expected) => {
  const request = client.get("/stats/", {
    adapter: (config) =>
      Promise.reject(new AxiosError("失敗", "", config, null, response as AxiosResponse)),
  });
  await expect(request).rejects.toThrow(expected);
});

it("取り消した通信は、失敗として記録せずそのまま伝える", async () => {
  const canceled = new CanceledError();
  const request = client.get("/stats/", { adapter: () => Promise.reject(canceled) });
  await expect(request).rejects.toBe(canceled);
  expect(console.error).not.toHaveBeenCalled();
});
