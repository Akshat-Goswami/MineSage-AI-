import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import LoginPage from "./page";

const replace = vi.fn();
const accept = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }) }));
vi.mock("next/link", () => ({ default: ({ children, ...props }: React.AnchorHTMLAttributes<HTMLAnchorElement>) => <a {...props}>{children}</a> }));
vi.mock("@/components/providers", () => ({ useAuth: () => ({ accept }) }));
vi.mock("@/lib/api", () => ({ login: vi.fn() }));
import { login } from "@/lib/api";

describe("login form", () => {
  beforeEach(() => { vi.clearAllMocks(); });
  it("sends credentials and enters the application", async () => {
    vi.mocked(login).mockResolvedValue({ id:"u", email:"user@example.com", full_name:"User", role:"mining_company", organization_id:"o" });
    render(<LoginPage/>);
    fireEvent.change(screen.getByLabelText(/email address/i), { target:{value:"user@example.com"} });
    fireEvent.change(screen.getByLabelText(/password/i), { target:{value:"password"} });
    fireEvent.click(screen.getByRole("button", {name:/sign in/i}));
    await waitFor(()=>expect(accept).toHaveBeenCalled());
    expect(replace).toHaveBeenCalledWith("/overview");
  });
  it("shows API failures", async () => {
    vi.mocked(login).mockRejectedValue(new Error("Email or password is incorrect"));
    render(<LoginPage/>);
    fireEvent.change(screen.getByLabelText(/email address/i), {target:{value:"user@example.com"}});
    fireEvent.change(screen.getByLabelText(/password/i), {target:{value:"wrong"}});
    fireEvent.click(screen.getByRole("button", {name:/sign in/i}));
    expect(await screen.findByRole("alert")).toHaveTextContent("Email or password is incorrect");
  });
});
