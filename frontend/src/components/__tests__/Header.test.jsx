import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import Header from "../Header";

describe("Header", () => {
  it("shows the user's name and avatar", () => {
    render(
      <Header
        user={{ display_name: "Kam", image_url: "https://example.com/avatar.jpg" }}
        onRefresh={() => {}}
        onLogout={() => {}}
      />
    );

    expect(screen.getByText("Kam")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Kam" })).toHaveAttribute("src", "https://example.com/avatar.jpg");
  });

  it("shows the user's initial when they have no avatar", () => {
    render(<Header user={{ display_name: "Kam", image_url: null }} onRefresh={() => {}} onLogout={() => {}} />);

    expect(screen.queryByRole("img")).not.toBeInTheDocument();
    expect(screen.getByText("K")).toBeInTheDocument();
  });

  it("calls onRefresh and onLogout from their buttons", () => {
    const onRefresh = vi.fn();
    const onLogout = vi.fn();
    render(<Header user={{ display_name: "Kam", image_url: null }} onRefresh={onRefresh} onLogout={onLogout} />);

    fireEvent.click(screen.getByRole("button", { name: /refresh/i }));
    fireEvent.click(screen.getByRole("button", { name: /log out/i }));

    expect(onRefresh).toHaveBeenCalledOnce();
    expect(onLogout).toHaveBeenCalledOnce();
  });
});
