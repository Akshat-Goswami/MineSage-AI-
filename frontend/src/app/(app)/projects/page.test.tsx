import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import Projects from "./page";
import { listProjects } from "@/lib/api";
vi.mock("@/lib/api",()=>({listProjects:vi.fn()}));
vi.mock("next/link",()=>({default:({children,...props}:React.AnchorHTMLAttributes<HTMLAnchorElement>)=><a {...props}>{children}</a>}));
describe("project listing",()=>{it("shows projects returned by API",async()=>{vi.mocked(listProjects).mockResolvedValue([{id:"p1",name:"North Block",mine_name:"North Mine",location:"Rajasthan",mineral_type:"Zinc",description:null,status:"active",organization_id:"o",owner_id:"u",created_at:"2026-01-01T00:00:00Z",updated_at:"2026-01-02T00:00:00Z"}]);const client=new QueryClient({defaultOptions:{queries:{retry:false}}});render(<QueryClientProvider client={client}><Projects/></QueryClientProvider>);expect(await screen.findByText("North Block")).toBeInTheDocument();expect(screen.getByText("Rajasthan")).toBeInTheDocument();});});
