"use client";
import { useRouter } from "next/navigation";
import { ProjectForm } from "@/components/project-form";
import { createProject } from "@/lib/api";
import type { Project } from "@/lib/types";
export default function NewProject(){const router=useRouter();return <div><p className="text-sm text-forest font-semibold mb-2">PROJECTS / NEW</p><h1 className="text-3xl font-bold mb-2">Create a project</h1><p className="muted mb-6">Project records are private to your organization.</p><ProjectForm submitLabel="Create project" onSubmit={async v=>{const p=await createProject(v as Pick<Project,"name"|"mine_name"|"location"|"mineral_type"|"description">);router.push(`/projects/${p.id}`);}}/></div>}
