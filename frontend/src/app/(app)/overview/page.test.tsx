import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import Overview from "./page";
import { getStats, listProjects } from "@/lib/api";
vi.mock("@/lib/api",()=>({getStats:vi.fn(),listProjects:vi.fn()}));
vi.mock("next/link",()=>({default:({children,...props}:React.AnchorHTMLAttributes<HTMLAnchorElement>)=><a {...props}>{children}</a>}));
function mount(){const client=new QueryClient({defaultOptions:{queries:{retry:false}}});return render(<QueryClientProvider client={client}><Overview/></QueryClientProvider>);}
describe("overview dashboard",()=>{
 it("renders live project/document counts and unavailable scrutiny indicators",async()=>{vi.mocked(getStats).mockResolvedValue({total_projects:2,total_documents:1,pending_scrutiny:null,completed_scrutiny:null,critical_findings:null,recent_activity:[]});vi.mocked(listProjects).mockResolvedValue([]);mount();expect(await screen.findByText("2")).toBeInTheDocument();expect(await screen.findByText("1")).toBeInTheDocument();expect(screen.getAllByText("—")).toHaveLength(3);expect(await screen.findByText("No projects yet")).toBeInTheDocument();});
 it("shows dashboard loading and error states",async()=>{let fail=false;vi.mocked(getStats).mockImplementation(async()=>{if(fail)throw new Error("API unavailable");return new Promise(()=>{});});vi.mocked(listProjects).mockResolvedValue([]);const view=mount();expect(screen.getAllByText(/loading/i).length).toBeGreaterThan(0);fail=true;view.unmount();mount();await waitFor(()=>expect(screen.getByRole("alert")).toHaveTextContent("API unavailable"));});
});
