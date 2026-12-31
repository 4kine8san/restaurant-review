import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import client from "../api/client";
import ChartPage from "./ChartPage";

vi.mock("recharts", async (importOriginal) => ({
  ...(await importOriginal<typeof import("recharts")>()),
  ResponsiveContainer: ({ children }: { children: React.ReactNode }) => children,
  // 描画には実際の大きさが要るため、渡されたデータだけを表示する
  BarChart: ({ data }: { data: { label: string }[] }) => <p>{data[0].label}</p>,
}));

it("前の軸の応答が後から届いても、選んだ軸のデータを表示する", async () => {
  const respond: ((label: string) => void)[] = [];
  vi.spyOn(client, "get").mockImplementation(
    () =>
      new Promise((resolve) => {
        respond.push((label) => resolve({ data: { data: [{ label, value: 1 }] } }));
      })
  );
  render(
    <MemoryRouter>
      <ChartPage />
    </MemoryRouter>
  );
  await userEvent.setup().click(screen.getByRole("button", { name: "星" }));
  await act(async () => respond[1]("星5"));
  await act(async () => respond[0]("寿司"));
  expect(screen.getByText("星5")).toBeTruthy();
  expect(screen.queryByText("寿司")).toBeNull();
});
