import { render, screen, waitFor } from "@testing-library/react";
import userEvent, { type UserEvent } from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import * as api from "../api/restaurants";
import type { Restaurant } from "../types";
import EditPage from "./EditPage";

vi.mock("../api/restaurants");
vi.mock("../api/masters", () => ({ listMasters: async () => [] }));

const RESTAURANT = {
  id: 1,
  name: "寿司屋",
  tabelog_id: null,
  is_overall_from_tabelog: false,
  rating_overall: 4.0,
  rating_food: 4.0,
  rating_service: null,
  rating_atmosphere: null,
  rating_cost_performance: null,
  rating_drinks: null,
  photos: [],
} as unknown as Restaurant;

beforeEach(() => {
  vi.mocked(api.createRestaurant).mockResolvedValue(RESTAURANT);
  vi.mocked(api.updateRestaurant).mockResolvedValue(RESTAURANT);
});

function open(path: string) {
  render(
    <MemoryRouter initialEntries={["/", path]}>
      <Routes>
        <Route path="/restaurants/:id/edit" element={<EditPage />} />
        <Route path="*" element={<p>別の画面</p>} />
      </Routes>
    </MemoryRouter>
  );
  return userEvent.setup();
}

async function openExisting(fields: Partial<Restaurant> = {}) {
  vi.mocked(api.getRestaurant).mockResolvedValue({ ...RESTAURANT, ...fields });
  const user = open("/restaurants/1/edit");
  await waitFor(() => expect(field("店名").value).toBe(RESTAURANT.name));
  return user;
}

/** 見出し(label)の下にある入力欄。label と入力欄が結び付いていないため、位置で探す */
function field(label: string) {
  const heading = screen.getByText(label, { selector: "label", exact: false });
  return heading.parentElement!.querySelector<HTMLInputElement | HTMLSelectElement>(
    "input, select"
  )!;
}
const overall = () =>
  screen.getByText("総合評価", { selector: "label" }).nextElementSibling!.textContent;
const save = (user: UserEvent) => user.click(screen.getByRole("button", { name: /保存|登録/ }));

it("総合評価は、入力した評価だけの平均になる", async () => {
  const user = open("/restaurants/new/edit");
  expect(overall()).toBe("-");
  await user.selectOptions(field("料理"), "3");
  expect(overall()).toBe("3.0");
  await user.selectOptions(field("サービス"), "3.5");
  expect(overall()).toBe("3.3"); // 3.25 は切り上げる
  await user.selectOptions(field("料理"), "");
  expect(overall()).toBe("3.5");
});

it("食べログの総合評価は、評価を変えても平均で上書きしない", async () => {
  const user = await openExisting({ is_overall_from_tabelog: true, rating_overall: 3.6 });
  await user.selectOptions(field("料理"), "5");
  expect(overall()).toBe("3.6");
  await save(user);
  await waitFor(() =>
    expect(api.updateRestaurant).toHaveBeenCalledWith(
      1,
      expect.objectContaining({ rating_overall: 3.6, rating_food: 5 })
    )
  );
});

it("食べログの店でも、総合評価が食べログの値でなければ平均を使う", async () => {
  const user = await openExisting({ tabelog_id: "13000001", rating_overall: 4.0 });
  await user.selectOptions(field("料理"), "5");
  expect(overall()).toBe("5.0");
});

it("新しい店を登録する", async () => {
  const user = open("/restaurants/new/edit");
  await user.type(field("店名"), "喫茶店");
  await save(user);
  expect(await screen.findByText("別の画面")).toBeTruthy();
  expect(api.createRestaurant).toHaveBeenCalledWith(
    expect.objectContaining({ name: "喫茶店", rating_overall: null, genre_id: null })
  );
});

it("店名が空白だけなら登録しない", async () => {
  const user = open("/restaurants/new/edit");
  await user.type(field("店名"), "  ");
  await save(user);
  expect(screen.getByText("店名は必須です")).toBeTruthy();
  expect(api.createRestaurant).not.toHaveBeenCalled();
});

it("保存に失敗したら、入力を残したまま理由を表示する", async () => {
  vi.mocked(api.updateRestaurant).mockRejectedValue(new Error("入力値が不正です"));
  const user = await openExisting();
  await save(user);
  expect(await screen.findByText("入力値が不正です")).toBeTruthy();
  expect(field("店名").value).toBe("寿司屋");
});

it("読み込みが終わるまで、失敗したときはその後も、保存できない", async () => {
  let fail!: () => void;
  vi.mocked(api.getRestaurant).mockReturnValue(
    new Promise((_, reject) => (fail = () => reject(new Error())))
  );
  open("/restaurants/1/edit");
  expect(screen.getByText("読み込み中...")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "保存" })).toBeNull();

  fail();
  expect(await screen.findByText("データの取得に失敗しました")).toBeTruthy();
  expect(screen.queryByText("読み込み中...")).toBeNull();
  expect(screen.queryByRole("button", { name: "保存" })).toBeNull();
});

it("自動補完は、見つかった項目だけを上書きする", async () => {
  vi.mocked(api.autofillRestaurant).mockResolvedValue({
    address: "東京都新宿区",
    phone: null,
    business_hours: null,
    regular_holiday: null,
  });
  const user = await openExisting({ phone: "03-0000-0000" });
  await user.click(screen.getByRole("button", { name: "自動補完" }));
  await waitFor(() => expect(field("住所").value).toBe("東京都新宿区"));
  expect(field("電話番号").value).toBe("03-0000-0000");
});
