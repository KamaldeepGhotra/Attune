import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import TrackMenu from "../TrackMenu";

const TRACK = { id: "1", name: "Would That I", external_urls: { spotify: "https://open.spotify.com/track/1" } };
const PLAYLISTS = [
  { id: "p1", name: "Gym", image_url: null, track_count: 4 },
  { id: "p2", name: "Car", image_url: null, track_count: 40 },
];

function renderMenu(props = {}) {
  const handlers = { onAdd: vi.fn(), onCreate: vi.fn() };
  render(
    <div>
      <p>outside</p>
      <TrackMenu track={TRACK} playlists={PLAYLISTS} excludeId="p1" isAdded={() => false} {...handlers} {...props} />
    </div>,
  );
  fireEvent.click(screen.getByRole("button", { name: "More options for Would That I" }));
  return handlers;
}

describe("TrackMenu", () => {
  it("lists other playlists, new playlist and Open in Spotify", () => {
    const { onAdd } = renderMenu();

    expect(screen.queryByRole("menuitem", { name: "Add to Gym" })).not.toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "+ New playlist…" })).toBeInTheDocument();
    const open = screen.getByRole("menuitem", { name: "Open in Spotify" });
    expect(open).toHaveAttribute("href", "https://open.spotify.com/track/1");
    expect(open).toHaveAttribute("target", "_blank");
    expect(open).toHaveAttribute("rel", "noopener noreferrer");

    fireEvent.click(screen.getByRole("menuitem", { name: "Add to Car" }));

    expect(onAdd).toHaveBeenCalledWith("p2");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("marks playlists the song was already added to", () => {
    renderMenu({ isAdded: (playlistId) => playlistId === "p2" });

    expect(screen.getByRole("menuitem", { name: "✓ Added to Car" })).toBeDisabled();
  });

  it("closes on Escape", () => {
    renderMenu();

    fireEvent.keyDown(document, { key: "Escape" });

    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("closes when clicking outside", () => {
    renderMenu();

    fireEvent.mouseDown(screen.getByText("outside"));

    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("creating a playlist from the menu calls onCreate with the trimmed name", () => {
    const { onCreate } = renderMenu();

    fireEvent.click(screen.getByRole("menuitem", { name: "+ New playlist…" }));
    const create = screen.getByRole("button", { name: "Create" });
    expect(create).toBeDisabled();
    fireEvent.change(screen.getByRole("textbox", { name: "New playlist name" }), { target: { value: "  Late Night " } });
    fireEvent.click(create);

    expect(onCreate).toHaveBeenCalledWith("Late Night");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("opens a Spotify search when the song's Spotify ID isn't known yet", () => {
    render(
      <TrackMenu
        track={{ id: "dz:99", name: "Indigo", artists: [{ name: "Sam Barber" }], external_urls: {} }}
        playlists={PLAYLISTS}
        excludeId="p1"
        isAdded={() => false}
        onAdd={vi.fn()}
        onCreate={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "More options for Indigo" }));

    expect(screen.getByRole("menuitem", { name: "Open in Spotify" })).toHaveAttribute(
      "href",
      "https://open.spotify.com/search/Indigo%20Sam%20Barber",
    );
  });
});
