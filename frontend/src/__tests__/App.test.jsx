import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import App from "../App";
import { mockFetch } from "../testUtils/mockFetch";

const ME = { status: 200, body: { display_name: "Kam", image_url: null } };
const RECOMMENDATIONS = {
  status: 200,
  body: { source: "discovery", tracks: [{ id: "1", name: "Song One", artists: [{ name: "Artist One" }] }] },
};

describe("App", () => {
  it("renders Login when the user is not authenticated", async () => {
    mockFetch({ "GET /me": { status: 401, body: {} } });

    render(<App />);

    expect(await screen.findByRole("link", { name: /connect spotify/i })).toBeInTheDocument();
  });

  it("checks login with /me, not the slow recommendations endpoint", async () => {
    const fetchMock = mockFetch({ "GET /me": { status: 401, body: {} } });

    render(<App />);
    await screen.findByRole("link", { name: /connect spotify/i });

    expect(fetchMock).toHaveBeenCalledOnce();
    expect(fetchMock.mock.calls[0][0]).toMatch(/\/me$/);
  });

  it("renders the header and recommendations when logged in", async () => {
    mockFetch({ "GET /me": ME, "GET /recommendations": RECOMMENDATIONS });

    render(<App />);

    expect(await screen.findByText("Kam")).toBeInTheDocument();
    expect(await screen.findByText("Song One")).toBeInTheDocument();
  });

  it("returns to Login after logging out", async () => {
    mockFetch({
      "GET /me": ME,
      "GET /recommendations": RECOMMENDATIONS,
      "POST /auth/logout": { status: 200, body: { status: "logged_out" } },
    });

    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: /log out/i }));

    expect(await screen.findByRole("link", { name: /connect spotify/i })).toBeInTheDocument();
  });

  it("returns to Login when the Spotify session has expired", async () => {
    mockFetch({ "GET /me": ME, "GET /recommendations": { status: 401, body: {} } });

    render(<App />);

    expect(await screen.findByRole("link", { name: /connect spotify/i })).toBeInTheDocument();
  });
});
