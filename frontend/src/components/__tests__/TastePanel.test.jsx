import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import TastePanel from "../TastePanel";

const PLAYLISTS = [
  { id: "p1", name: "Gym", image_url: null, track_count: 4 },
  { id: "p2", name: "Rap", image_url: null, track_count: 1 },
];

function renderPanel(props = {}) {
  const onSubmit = vi.fn();
  render(<TastePanel onSubmit={onSubmit} disabled={false} playlists={PLAYLISTS} {...props} />);
  return onSubmit;
}

describe("TastePanel", () => {
  it("submits recent listening with no vibe by default", () => {
    const onSubmit = renderPanel();

    fireEvent.click(screen.getByRole("button", { name: /find songs/i }));

    expect(onSubmit).toHaveBeenCalledWith({ based_on: "recent" });
  });

  it("submits all-time listening when chosen", () => {
    const onSubmit = renderPanel();

    fireEvent.click(screen.getByRole("button", { name: "All-time" }));
    fireEvent.click(screen.getByRole("button", { name: /find songs/i }));

    expect(onSubmit).toHaveBeenCalledWith({ based_on: "all_time" });
  });

  it("includes chosen vibe chips and text, and clears a chip when clicked again", () => {
    const onSubmit = renderPanel();

    fireEvent.click(screen.getByRole("button", { name: "chill" }));
    fireEvent.click(screen.getByRole("button", { name: "low" }));
    fireEvent.click(screen.getByRole("button", { name: "study" }));
    fireEvent.click(screen.getByRole("button", { name: "workout" }));
    fireEvent.click(screen.getByRole("button", { name: "workout" }));
    fireEvent.change(screen.getByRole("textbox", { name: /describe the vibe/i }), {
      target: { value: "rainy day" },
    });
    fireEvent.click(screen.getByRole("button", { name: /find songs/i }));

    expect(onSubmit).toHaveBeenCalledWith({ based_on: "recent", mood: "chill", energy: "low", vibe: "rainy day" });
  });

  it("lists the user's playlists and requires choosing one before searching", async () => {
    const onSubmit = renderPanel();

    fireEvent.click(screen.getByRole("button", { name: "Playlist" }));
    const select = await screen.findByRole("combobox", { name: /playlist/i });
    expect(screen.getByRole("option", { name: "Gym (4 songs)" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Rap (1 song)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /find songs/i })).toBeDisabled();

    fireEvent.change(select, { target: { value: "p1" } });
    fireEvent.click(screen.getByRole("button", { name: /find songs/i }));

    expect(onSubmit).toHaveBeenCalledWith({ based_on: "playlist", playlist_id: "p1" });
  });

  it("disables searching while a search is already running", () => {
    renderPanel({ disabled: true });

    expect(screen.getByRole("button", { name: /finding/i })).toBeDisabled();
  });
});
