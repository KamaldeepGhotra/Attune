import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { mockFetch } from "../../testUtils/mockFetch";
import Dashboard from "../Dashboard";

const NEW_TRACK = {
  id: "1",
  name: "Would That I",
  artists: [{ name: "Hozier" }],
  album: { images: [{ url: "https://example.com/art.jpg" }] },
  external_urls: { spotify: "https://open.spotify.com/track/1" },
  reason: "Soulful acoustic vibe like Noah Kahan",
};

function recommendationUrls(fetchMock) {
  return fetchMock.mock.calls.map(([url]) => url).filter((url) => url.includes("/recommendations"));
}

describe("Dashboard", () => {
  it("shows a loading state while recommendations are being found", () => {
    global.fetch = vi.fn(() => new Promise(() => {}));

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);

    expect(screen.getByRole("status")).toHaveTextContent(/finding new songs/i);
  });

  it("renders each track with its reason and an Open in Spotify link", async () => {
    mockFetch({ "GET /recommendations": { status: 200, body: { source: "discovery", tracks: [NEW_TRACK] } } });

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);

    expect(await screen.findByText("Would That I")).toBeInTheDocument();
    expect(screen.getByText("Hozier")).toBeInTheDocument();
    expect(screen.getByText(/soulful acoustic vibe like noah kahan/i)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /would that i/i })).toHaveAttribute("src", "https://example.com/art.jpg");
    const openLink = screen.getByRole("link", { name: /open would that i in spotify/i });
    expect(openLink).toHaveAttribute("href", "https://open.spotify.com/track/1");
    expect(openLink).toHaveAttribute("target", "_blank");
    expect(screen.getByText(/1 new song/i)).toBeInTheDocument();
  });

  it("tells the user when it fell back to songs they already know", async () => {
    const knownTrack = { ...NEW_TRACK, reason: undefined };
    mockFetch({ "GET /recommendations": { status: 200, body: { source: "fallback", tracks: [knownTrack] } } });

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);

    expect(await screen.findByText(/songs you already know/i)).toBeInTheDocument();
  });

  it("asks for recommendations based on recent listening by default", async () => {
    const fetchMock = mockFetch({
      "GET /recommendations": { status: 200, body: { source: "discovery", tracks: [NEW_TRACK] } },
    });

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);
    await screen.findByText("Would That I");

    expect(recommendationUrls(fetchMock)[0]).toContain("based_on=recent");
  });

  it("re-fetches with the chosen vibe when Find songs is clicked", async () => {
    const fetchMock = mockFetch({
      "GET /recommendations": { status: 200, body: { source: "discovery", tracks: [NEW_TRACK] } },
    });

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);
    await screen.findByText("Would That I");
    fireEvent.click(screen.getByRole("button", { name: "chill" }));
    fireEvent.click(screen.getByRole("button", { name: /find songs/i }));

    await vi.waitFor(() => expect(recommendationUrls(fetchMock)).toHaveLength(2));
    expect(recommendationUrls(fetchMock)[1]).toContain("mood=chill");
  });

  it("shows an error with a retry button that fetches again", async () => {
    let calls = 0;
    mockFetch({
      "GET /recommendations": () => {
        calls += 1;
        return calls === 1
          ? { status: 500, body: {} }
          : { status: 200, body: { source: "discovery", tracks: [NEW_TRACK] } };
      },
    });

    render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);

    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't load/i);
    fireEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(await screen.findByText("Would That I")).toBeInTheDocument();
  });

  it("reports an expired session instead of showing an error", async () => {
    mockFetch({ "GET /recommendations": { status: 401, body: {} } });
    const onSessionExpired = vi.fn();

    render(<Dashboard refreshKey={0} onSessionExpired={onSessionExpired} />);

    await vi.waitFor(() => expect(onSessionExpired).toHaveBeenCalledOnce());
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("fetches again when refreshKey changes", async () => {
    const fetchMock = mockFetch({
      "GET /recommendations": { status: 200, body: { source: "discovery", tracks: [NEW_TRACK] } },
    });

    const { rerender } = render(<Dashboard refreshKey={0} onSessionExpired={() => {}} />);
    await screen.findByText("Would That I");
    rerender(<Dashboard refreshKey={1} onSessionExpired={() => {}} />);

    await vi.waitFor(() => expect(recommendationUrls(fetchMock)).toHaveLength(2));
  });
});
