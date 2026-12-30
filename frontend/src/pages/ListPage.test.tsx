import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { listRestaurants } from "../api/restaurants";
import type { Restaurant } from "../types";
import ListPage from "./ListPage";

vi.mock("../api/restaurants", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/restaurants")>()),
  listRestaurants: vi.fn(),
}));
vi.mock("../api/masters", () => ({ listMasters: async () => [] }));

const RESTAURANT = { id: 1, name: "寿司屋", thumbnail_photo_id: 7 } as Restaurant;

beforeEach(() => {
  sessionStorage.clear();
  vi.mocked(listRestaurants).mockResolvedValue({
    total: 1,
    page: 1,
    per_page: 50,
    items: [RESTAURANT, { ...RESTAURANT, id: 2, name: "喫茶店", thumbnail_photo_id: null }],
  });
});

async function open() {
  render(
    <MemoryRouter>
      <ListPage isAdmin={false} onLogin={async () => true} onLogout={() => {}} />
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

it("写真のある店だけにサムネイルを表示する", async () => {
  await open();
  const images = screen.getAllByRole<HTMLImageElement>("img");
  expect(images.map((i) => i.getAttribute("src"))).toEqual(["/api/photos/7/thumb/"]);
});
