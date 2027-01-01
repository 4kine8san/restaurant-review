import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { deleteRestaurant, listRestaurants } from "../api/restaurants";
import type { Restaurant } from "../types";
import ListPage from "./ListPage";

vi.mock("../api/restaurants", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/restaurants")>()),
  listRestaurants: vi.fn(),
  deleteRestaurant: vi.fn(),
}));
vi.mock("../api/masters", () => ({ listMasters: async () => [] }));

const RESTAURANT = {
  id: 1,
  name: "寿司屋",
  thumbnail_photo_id: 7,
  thumbnail_rotation: 90,
} as Restaurant;

beforeEach(() => {
  sessionStorage.clear();
  vi.mocked(listRestaurants).mockResolvedValue({
    total: 1,
    page: 1,
    per_page: 50,
    items: [RESTAURANT, { ...RESTAURANT, id: 2, name: "喫茶店", thumbnail_photo_id: null }],
  });
});

async function open({ isAdmin = false } = {}) {
  render(
    <MemoryRouter>
      <ListPage isAdmin={isAdmin} onLogin={async () => true} onLogout={() => {}} />
    </MemoryRouter>
  );
  await screen.findByText("寿司屋");
  return userEvent.setup();
}
const lastParams = () => vi.mocked(listRestaurants).mock.lastCall![0];

it("利用シーンで絞り込み、ダウンロードにも同じ条件を使う", async () => {
  const user = await open();
  await user.selectOptions(screen.getByDisplayValue("利用シーン: すべて"), "夜");
  await waitFor(() => expect(lastParams()).toMatchObject({ scene: "夜", page: 1 }));
  const csv = new URL((await screen.findByText<HTMLAnchorElement>("CSV")).href);
  expect(csv.searchParams.get("scene")).toBe("夜");

  await user.click(screen.getByRole("button", { name: "クリア" }));
  await waitFor(() => expect(lastParams().scene).toBeUndefined());
});

it("前の条件の応答が後から届いても、今の条件の結果を表示する", async () => {
  const user = await open();
  const respond: Record<string, (name: string) => void> = {};
  vi.mocked(listRestaurants).mockImplementation(
    ({ scene }) =>
      new Promise((resolve) => {
        respond[scene!] = (name) =>
          resolve({ total: 1, page: 1, per_page: 50, items: [{ ...RESTAURANT, name }] });
      })
  );
  await user.selectOptions(screen.getByDisplayValue("利用シーン: すべて"), "昼");
  await user.selectOptions(screen.getByDisplayValue("昼"), "夜");
  await act(async () => respond["夜"]("夜の店"));
  await act(async () => respond["昼"]("昼の店"));
  expect(screen.getByText("夜の店")).toBeTruthy();
  expect(screen.queryByText("昼の店")).toBeNull();
});

it("削除したら一覧を取得し直す", async () => {
  vi.mocked(deleteRestaurant).mockResolvedValue();
  vi.spyOn(window, "confirm").mockReturnValue(true);
  const user = await open({ isAdmin: true });
  const count = vi.mocked(listRestaurants).mock.calls.length;
  await user.click(screen.getAllByRole("button", { name: "削除" })[0]);
  await waitFor(() => expect(listRestaurants).toHaveBeenCalledTimes(count + 1));
  expect(deleteRestaurant).toHaveBeenCalledWith(1);
});

it("写真のある店だけにサムネイルを表示する", async () => {
  await open();
  const images = screen.getAllByRole<HTMLImageElement>("img");
  expect(images.map((i) => i.getAttribute("src"))).toEqual(["/api/photos/7/thumb/?v=90"]);
});
