import { useState } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import DateInput from "./DateInput";

function setup(initial = "") {
  function Form() {
    const [value, setValue] = useState(initial);
    return <DateInput value={value} onChange={setValue} />;
  }
  render(<Form />);
  return { user: userEvent.setup(), input: screen.getByRole<HTMLInputElement>("textbox") };
}

it.each([
  ["20260419", "2026/04/19"],
  ["2026-04-19", "2026/04/19"],
  ["2026/04/19", "2026/04/19"],
  ["2026/04", "2026/04"],
  ["2026/4/9", "2026/04/09"],
  ["2026-4-19", "2026/04/19"],
  ["2026/4", "2026/04"],
  ["不明", "不明"],
])("%s と入力して欄を離れると %s になる", async (typed, expected) => {
  const { user, input } = setup();
  await user.type(input, typed);
  await user.tab();
  expect(input.value).toBe(expected);
});

it("カレンダーは入力済みの月を開き、選んだ日を入力する", async () => {
  const { user, input } = setup("2026/04/19");
  await user.click(screen.getByTitle("カレンダーで選択"));
  expect(screen.getByText("2026年 4月")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "5" }));
  expect(input.value).toBe("2026/04/05");
  expect(screen.queryByText("2026年 4月")).toBeNull();
});

it.each(["2026/13/01", "2026/00/01", "2026"])(
  "月が正しくない %s では、カレンダーは今月を開く",
  async (initial) => {
    const { user, input } = setup(initial);
    await user.click(screen.getByTitle("カレンダーで選択"));
    const month = new Date().getMonth() + 1;
    expect(screen.getByText(`2026年 ${month}月`)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "5" }));
    expect(input.value).toBe(`2026/${String(month).padStart(2, "0")}/05`);
  }
);

it.each([
  ["2026/01/31", "◀", "2025年 12月", 31],
  ["2026/12/01", "▶", "2027年 1月", 31],
  ["2028/01/31", "▶", "2028年 2月", 29],
])("%s から %s で %s(%i 日間)へ移る", async (initial, arrow, title, days) => {
  const { user } = setup(initial);
  await user.click(screen.getByTitle("カレンダーで選択"));
  await user.click(screen.getByRole("button", { name: arrow }));
  expect(screen.getByText(title)).toBeTruthy();
  expect(screen.getAllByRole("button", { name: /^\d+$/ })).toHaveLength(days);
});
