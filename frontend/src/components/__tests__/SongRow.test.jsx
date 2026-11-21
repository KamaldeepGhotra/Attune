import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import SongRow from "../SongRow";

const TRACK = {
  id: "1",
  name: "Straight and Narrow",
  artists: [{ name: "Sam Barber" }],
  album: { images: [{ url: "https://img" }] },
  reason: "Fans of Zach Bryan also listen to Sam Barber",
  tags: ["Mellow", "86 BPM"],
};

function renderRow(props = {}) {
  const handlers = { onAdd: vi.fn(), onReject: vi.fn(), onTogglePreview: vi.fn() };
  render(
    <ul>
      <SongRow track={TRACK} {...handlers} {...props} />
    </ul>,
  );
  return handlers;
}

describe("SongRow", () => {
  it("shows reason and sound tags", () => {
    renderRow();

    expect(screen.getByText("Straight and Narrow")).toBeInTheDocument();
    expect(screen.getByText("Fans of Zach Bryan also listen to Sam Barber")).toBeInTheDocument();
    expect(screen.getByText("Mellow")).toBeInTheDocument();
    expect(screen.getByText("86 BPM")).toBeInTheDocument();
  });

  it("Not for me calls onReject", () => {
    const { onReject } = renderRow();

    fireEvent.click(screen.getByRole("button", { name: "Not for me" }));

    expect(onReject).toHaveBeenCalledOnce();
  });

  it("Add calls onAdd and shows progress while adding", () => {
    const { onAdd } = renderRow();
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(onAdd).toHaveBeenCalledOnce();
  });

  it("shows Adding while the add is in flight", () => {
    renderRow({ adding: true });

    expect(screen.getByRole("button", { name: "Adding…" })).toBeDisabled();
  });
});
