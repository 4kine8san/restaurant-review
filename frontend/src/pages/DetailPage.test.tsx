import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { getRestaurant } from "../api/restaurants";
import type { Restaurant } from "../types";
import DetailPage from "./DetailPage";

vi.mock("../api/restaurants");

it("回転した写真は、ブラウザーに古い向きが残らない URL で表示する", async () => {
  vi.mocked(getRestaurant).mockResolvedValue({
    id: 1,
    name: "寿司屋",
    thumbnail_photo_id: 7,
    thumbnail_rotation: 90,
    photos: [
      { id: 7, sort_order: 0, rotation: 90 },
      { id: 8, sort_order: 1, rotation: 0 },
    ],
  } as Restaurant);
  render(
    <MemoryRouter>
      <DetailPage isAdmin={false} />
    </MemoryRouter>
  );
  await screen.findByText("写真 (2枚)");
  expect(screen.getAllByRole("img").map((image) => image.getAttribute("src"))).toEqual([
    "/api/photos/7/thumb/?v=90",
    "/api/photos/7/thumb/?v=90",
    "/api/photos/8/thumb/",
  ]);
});
