import { useState } from "react";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import * as api from "../api/photos";
import PhotoManager from "./PhotoManager";

vi.mock("../api/photos", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/photos")>()),
  uploadPhoto: vi.fn(),
  rotatePhoto: vi.fn(),
}));

function Page() {
  const [photos, setPhotos] = useState([
    { id: 1, sort_order: 0, rotation: 0 },
    { id: 2, sort_order: 1, rotation: 0 },
  ]);
  return <PhotoManager restaurantId={1} photos={photos} onChange={setPhotos} />;
}

/** 応答を待たせ、返した関数を呼んだときに返す */
function hold<T>(mock: (...args: never[]) => Promise<T>) {
  let respond!: (value: T) => void;
  vi.mocked(mock).mockReset();
  vi.mocked(mock).mockReturnValueOnce(new Promise((resolve) => (respond = resolve)));
  return (value: T) => act(async () => respond(value));
}
const drop = () =>
  fireEvent.drop(screen.getByText("📷"), {
    dataTransfer: { files: [new File([""], "a.png", { type: "image/png" })] },
  });
const sources = () =>
  screen.getAllByRole("img").map((image) => image.getAttribute("src")!.replace("/api/photos/", ""));

it("アップロード中は、ほかの写真操作と追加のドロップを受け付けない", async () => {
  const finishUpload = hold(api.uploadPhoto);
  render(<Page />);
  drop();
  drop();
  expect(api.uploadPhoto).toHaveBeenCalledTimes(1);
  const buttons = screen.getAllByRole<HTMLButtonElement>("button");
  expect(buttons).toHaveLength(8);
  expect(buttons.every((button) => button.disabled)).toBe(true);
  expect(document.querySelectorAll('[draggable="true"]')).toHaveLength(0);

  await finishUpload({ id: 3, sort_order: 2 });
  expect(sources()).toEqual(["1/thumb/", "2/thumb/", "3/thumb/"]);
  expect(screen.getAllByRole<HTMLButtonElement>("button").some((b) => b.disabled)).toBe(false);
});

it("回転の応答がアップロードより後に届いても、追加した写真を消さない", async () => {
  const finishRotate = hold(api.rotatePhoto);
  const finishUpload = hold(api.uploadPhoto);
  render(<Page />);
  fireEvent.click(screen.getAllByTitle("回転")[0]);
  drop();
  await finishUpload({ id: 3, sort_order: 2 });
  await finishRotate(90);
  expect(sources()).toEqual(["1/thumb/?v=90", "2/thumb/", "3/thumb/"]);
});

it("回転中は同じ写真を回転できず、サーバーが返した角度を使う", async () => {
  const finishRotate = hold(api.rotatePhoto);
  render(<Page />);
  const [first, second] = screen.getAllByTitle<HTMLButtonElement>("回転");
  fireEvent.click(first);
  fireEvent.click(first);
  expect(api.rotatePhoto).toHaveBeenCalledTimes(1);
  expect([first.disabled, second.disabled]).toEqual([true, false]);

  await finishRotate(270);
  expect(sources()).toEqual(["1/thumb/?v=270", "2/thumb/"]);
  expect(first.disabled).toBe(false);
});
