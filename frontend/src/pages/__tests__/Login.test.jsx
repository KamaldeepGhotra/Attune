import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { mockFetch } from "../../testUtils/mockFetch";
import Login from "../Login";

const LINK = "https://open.spotify.com/playlist/3lVzlSt4PkFeBkot8DMlTZ";

function pasteLink(onStarted = vi.fn()) {
  render(<Login onStarted={onStarted} />);
  fireEvent.change(screen.getByLabelText(/paste a link/i), { target: { value: LINK } });
  fireEvent.click(screen.getByRole("button", { name: "Find new songs" }));
  return onStarted;
}

describe("Login", () => {
  afterEach(() => window.history.replaceState(null, "", "/"));

  it("renders a link to the backend login route", () => {
    render(<Login />);

    const link = screen.getByRole("link", { name: /connect spotify/i });
    expect(link).toHaveAttribute("href", "http://127.0.0.1:8000/auth/login");
  });

  it("links to the privacy policy", () => {
    render(<Login />);

    expect(screen.getByRole("link", { name: "Privacy" })).toHaveAttribute("href", "/privacy.html");
  });

  it("starts as a guest from a pasted playlist link", async () => {
    const fetchMock = mockFetch({ "POST /guest": { status: 201, body: { status: "started" } } });

    const onStarted = pasteLink();

    await waitFor(() => expect(onStarted).toHaveBeenCalledOnce());
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ links: LINK });
  });

  it("explains a playlist it can't open and lets the visitor try again", async () => {
    mockFetch({ "POST /guest": { status: 404, body: {} } });

    const onStarted = pasteLink();

    expect(await screen.findByRole("alert")).toHaveTextContent("It has to be public");
    expect(screen.getByRole("button", { name: "Find new songs" })).toBeEnabled();
    expect(onStarted).not.toHaveBeenCalled();
  });

  it("points people Spotify turned away to the playlist link", () => {
    window.history.replaceState(null, "", "/?login=failed");
    render(<Login />);

    expect(screen.getByRole("alert")).toHaveTextContent("anyone can paste a playlist link");
  });
});
